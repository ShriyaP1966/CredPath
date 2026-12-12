"""Service layer between the API and the recourse engine (task T3, Member 1's side).

The API layer (Member 4) builds one :class:`RecourseService` at start-up from a verified model
bundle and calls :meth:`RecourseService.recourse` per request. The service:

* takes **only** ``Predictor`` objects and parsed assets (schema, policy, background rows,
  provenance), never a file path or a model library, so any model family works;
* builds the plausibility checker **once** (it costs O(n_background^2)), not per request;
* runs the warranty-aware search, rounds the output per ``policy.api_guard.output_decimals`` and
  caches it by ``input hash + bundle hash + config hash`` (an injected cache; this module keeps
  no global state);
* raises typed errors and leaves the HTTP status / error-key mapping to the API.

Concurrency: a search is CPU-bound (about 0.4 s typical). Call it from a worker thread
(``def`` route or ``run_in_threadpool``), never directly on the event loop. The service holds no
mutable state besides the cache, and :class:`InMemoryRecourseCache` is lock-protected. Two
simultaneous identical requests may both compute; the results are identical (deterministic).
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.errors import ConfigError, RecourseInputError
from credpath.common.hashing import canonical_hash
from credpath.common.models import Predictor, Provenance, RecourseResult, Scalar
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.output import round_result
from credpath.recourse.plausibility import PlausibilityModel, build_plausibility
from credpath.recourse.robust import find_robust_paths, recourse_cache_key
from credpath.recourse.search import find_paths


class RecourseCache(Protocol):
    """What the service needs from a cache. Values are immutable ``RecourseResult`` objects."""

    def get(self, key: str) -> RecourseResult | None:
        """Return the cached result or ``None``."""
        ...

    def put(self, key: str, value: RecourseResult) -> None:
        """Store a result."""
        ...


class InMemoryRecourseCache:
    """Thread-safe LRU cache. For production, an external cache can implement the same protocol."""

    def __init__(self, max_entries: int) -> None:
        """Create an empty cache.

        Args:
            max_entries: Capacity (from app configuration), at least 1.

        Raises:
            ConfigError: ``max_entries`` is below 1.
        """
        if max_entries < 1:
            raise ConfigError(f"max_entries must be at least 1, got {max_entries}")
        self._max = max_entries
        self._items: OrderedDict[str, RecourseResult] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> RecourseResult | None:
        with self._lock:
            value = self._items.get(key)
            if value is None:
                self._misses += 1
                return None
            self._items.move_to_end(key)
            self._hits += 1
            return value

    def put(self, key: str, value: RecourseResult) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)

    @property
    def hits(self) -> int:
        """Number of successful lookups so far (observability and tests)."""
        with self._lock:
            return self._hits

    @property
    def misses(self) -> int:
        """Number of failed lookups so far."""
        with self._lock:
            return self._misses

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


class VerifiedBundleLike(Protocol):
    """The shape of Member 3's verified model bundle, as announced for ``credpath.ml.bundle``.

    ``credpath.ml.bundle.load_bundle(bundle_dir)`` returns an object with these read-only
    attributes (names confirmed by Member 3). This protocol exists so recourse can be written and
    tested **without importing ``credpath.ml``**; any object with these attributes works,
    including a test double. Contract for the models: each one is a ``Predictor`` whose
    ``predict_proba`` returns calibrated risk in [0, 1], lower is safer, on the main model's scale;
    calibration is applied inside each ``predict_proba`` (the bundle has no separate calibration
    attribute).

    The real bundle also has ``stability_ensemble`` (5 models, for XAI stability only),
    ``manifest``, ``bundle_hash`` and ``reliability_meta``. Recourse **never reads** any of them:
    they are deliberately not part of this protocol, and a test fails if recourse code names
    ``stability_ensemble``. The warranty uses ``warranty_ensemble`` only.

    ``background`` holds the real rows in ``schema.model_features`` order (derived columns
    included); the plausibility model needs the input columns and recomputes the derived ones.
    """

    @property
    def main_model(self) -> Predictor:
        """The model that decides approval."""
        ...

    @property
    def warranty_ensemble(self) -> Sequence[Predictor]:
        """The K ensemble members used for the warranty (not the evaluation ensemble)."""
        ...

    @property
    def background(self) -> pd.DataFrame:
        """Real rows used for plausibility."""
        ...

    @property
    def schema(self) -> FeatureSchema:
        """The feature schema the bundle was trained with."""
        ...

    @property
    def policy(self) -> PolicyConfig:
        """The policy the bundle was built with."""
        ...

    @property
    def provenance(self) -> Provenance:
        """Model version, bundle hash and config hash."""
        ...


_BUNDLE_ATTRIBUTES = (
    "main_model",
    "warranty_ensemble",
    "background",
    "schema",
    "policy",
    "provenance",
)


@dataclass(frozen=True)
class RecourseAssets:
    """Everything recourse needs from a loaded model bundle (Member 3's loader supplies these)."""

    schema: FeatureSchema
    policy: PolicyConfig
    predictor: Predictor
    ensemble: Sequence[Predictor]
    background: pd.DataFrame
    provenance: Provenance

    @classmethod
    def from_bundle(cls, bundle: VerifiedBundleLike) -> RecourseAssets:
        """Build the assets from a verified bundle (the future ``load_bundle`` result).

        Args:
            bundle: Any object shaped like :class:`VerifiedBundleLike`.

        Returns:
            The assets, with ``main_model`` as ``predictor`` and ``warranty_ensemble`` as
            ``ensemble``.

        Raises:
            RecourseInputError: An attribute is missing, a model is not a ``Predictor``, the
                warranty ensemble is empty, or the background is empty. (Whether a model's output
                is really calibrated risk in [0, 1] is checked on every call by
                ``checked_predict_proba``.)
        """
        missing = [name for name in _BUNDLE_ATTRIBUTES if not hasattr(bundle, name)]
        if missing:
            raise RecourseInputError(f"bundle is missing attributes {missing}")
        main, members = bundle.main_model, list(bundle.warranty_ensemble)
        if not isinstance(main, Predictor):
            raise RecourseInputError("bundle.main_model is not a Predictor")
        if not members:
            raise RecourseInputError("bundle.warranty_ensemble is empty")
        bad = [i for i, member in enumerate(members) if not isinstance(member, Predictor)]
        if bad:
            raise RecourseInputError(f"bundle.warranty_ensemble members {bad} are not Predictors")
        if bundle.background.empty:
            raise RecourseInputError("bundle.background has no rows")
        return cls(
            schema=bundle.schema,
            policy=bundle.policy,
            predictor=main,
            ensemble=members,
            background=bundle.background,
            provenance=bundle.provenance,
        )


class RecourseService:
    """Recourse for one verified bundle. Build once at start-up; share across requests."""

    def __init__(self, assets: RecourseAssets, cache: RecourseCache) -> None:
        """Build the service (computes the plausibility model once).

        Args:
            assets: Schema, policy, main model, warranty ensemble, background rows, provenance.
            cache: Where results are cached (see :class:`RecourseCache`).

        Raises:
            RecourseInputError: The background rows cannot support plausibility checking.
        """
        self._assets = assets
        self._cache = cache
        policy = assets.policy
        self._plausibility: PlausibilityModel = build_plausibility(
            assets.background,
            assets.schema,
            knn_k=policy.plausibility.knn_k,
            radius_percentile=policy.plausibility.radius_percentile,
        )

    @property
    def provenance(self) -> Provenance:
        """The provenance stamped on every result."""
        return self._assets.provenance

    def cache_key(self, applicant: Mapping[str, Scalar], *, with_warranty: bool = True) -> str:
        """Cache key: input hash + bundle hash + config hash (+ whether warranty is computed)."""
        base = recourse_cache_key(applicant, self._assets.schema, self._assets.provenance)
        return canonical_hash({"key": base, "with_warranty": with_warranty})

    def cached(
        self, applicant: Mapping[str, Scalar], *, with_warranty: bool = True
    ) -> RecourseResult | None:
        """Return the cached result if there is one. Never computes, so it is safe on the fast
        path (for example to attach recourse to ``/v1/decisions`` only when already available)."""
        return self._cache.get(self.cache_key(applicant, with_warranty=with_warranty))

    def recourse(
        self, applicant: Mapping[str, Scalar], *, with_warranty: bool = True
    ) -> RecourseResult:
        """Return recourse for a rejected applicant, rounded for output and cached.

        Args:
            applicant: Values of the applicant's input features (already validated by the API).
            with_warranty: ``True`` runs the warranty-aware search (the product); ``False`` runs the
                plain search (``warranty`` stays ``None``), which is faster.

        Returns:
            A rounded ``RecourseResult`` (statuses: ``feasible``, ``low_warranty``,
            ``no_feasible_path``). Identical inputs give identical results.

        Raises:
            ApplicantNotRejectedError: The model already approves this applicant (not cached).
            RecourseInputError: Invalid applicant values or an empty ensemble.
            PredictorOutputError: A model violated the Predictor output contract.
            FormulaEvaluationError: A derived feature failed on this applicant's values.
        """
        key = self.cache_key(applicant, with_warranty=with_warranty)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        a = self._assets
        if with_warranty:
            exact = find_robust_paths(
                applicant,
                predictor=a.predictor,
                ensemble=a.ensemble,
                schema=a.schema,
                policy=a.policy,
                background=a.background,
                provenance=a.provenance,
                plausibility=self._plausibility,
            )
        else:
            exact = find_paths(
                applicant,
                predictor=a.predictor,
                schema=a.schema,
                policy=a.policy,
                background=a.background,
                provenance=a.provenance,
                plausibility=self._plausibility,
            )
        rounded = round_result(exact, a.policy.api_guard.output_decimals)
        self._cache.put(key, rounded)
        return rounded
