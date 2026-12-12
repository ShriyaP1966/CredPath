"""Recourse methods used as benchmarks (task T6): CredPath itself, a naive baseline and DiCE.

All three implement ``RecourseMethod`` (see ``evaluation.py``) and are scored by the same code.

* :class:`CredPathRobust`: the product, ``find_robust_paths`` (margin widening, warranty,
  plausibility, diversity).
* :class:`NaiveNearestBoundary`: our own search with margin 0, no warranty filter and no diversity
  search: the cheapest changes that just reach the approval boundary (the "naive nearest-boundary"
  baseline of the plan).
* :class:`DiceBaseline`: DiCE (``dice-ml``, optional ``bench`` extra). For every applicant it is
  given ``features_to_vary`` and a ``permitted_range`` derived from **the same candidate moves the
  CredPath search uses** (direction, bounds, ``max_step_multiples``, allowed category transitions,
  observed range), so it starts with the same feasibility information. DiCE still ignores the
  ``max_changes`` limit and the step grid, and the evaluation *measures* any violation instead of
  assuming none.

Nothing here claims a method is better. Fairness note for DiCE: its decision boundary is 0.5, so it
is given a monotone rescaling of the risk (odds divided by the approval-threshold odds) that maps
the lender's approval threshold to exactly 0.5.
"""

from __future__ import annotations

import contextlib
import io
import warnings
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from credpath.common.config import PolicyConfig
from credpath.common.errors import BaselineDependencyError
from credpath.common.models import Predictor, Provenance, Scalar, checked_predict_proba
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.recourse.candidates import generate_candidates
from credpath.recourse.evaluation import Proposal
from credpath.recourse.plausibility import PlausibilityModel
from credpath.recourse.robust import find_robust_paths
from credpath.recourse.search import find_paths

# Name of the outcome column handed to DiCE (must not clash with a feature name).
_DICE_OUTCOME = "credpath_outcome"
# Text of the exception DiCE raises when no counterfactual exists within the permitted ranges.
_DICE_NO_RESULT = "no counterfactuals found"  # compared in lower case
# Keeps risks away from exactly 0 and 1 so the odds rescaling stays finite.
_RISK_EPSILON = 1e-9
# Tolerance when deciding that a DiCE counterfactual changed a numeric feature.
_CHANGE_TOLERANCE = 1e-9


def _changes_from(result_paths: Sequence[Any]) -> list[dict[str, Scalar]]:
    return [{step.feature: step.to_value for step in path.steps} for path in result_paths]


class CredPathRobust:
    """The product: warranty-aware recourse (``find_robust_paths``)."""

    name = "CredPath (warranty-aware)"

    def __init__(
        self,
        *,
        predictor: Predictor,
        ensemble: Sequence[Predictor],
        schema: FeatureSchema,
        policy: PolicyConfig,
        background: pd.DataFrame,
        provenance: Provenance,
        plausibility: PlausibilityModel,
    ) -> None:
        self._args = {
            "predictor": predictor,
            "ensemble": ensemble,
            "schema": schema,
            "policy": policy,
            "background": background,
            "provenance": provenance,
            "plausibility": plausibility,
        }
        self.status_counts: Counter[str] = Counter()

    def propose(self, applicant: Mapping[str, Scalar]) -> Proposal:
        result = find_robust_paths(applicant, **self._args)  # type: ignore[arg-type]
        self.status_counts[result.status.value] += 1
        return Proposal(paths=_changes_from(result.paths))


class NaiveNearestBoundary:
    """Margin 0, no warranty filter, no diversity search: the nearest way across the boundary."""

    name = "naive nearest-boundary"

    def __init__(
        self,
        *,
        predictor: Predictor,
        schema: FeatureSchema,
        policy: PolicyConfig,
        background: pd.DataFrame,
        provenance: Provenance,
        plausibility: PlausibilityModel,
    ) -> None:
        naive = policy.recourse.model_copy(
            update={"margin": 0.0, "margin_max": 0.0, "diversity_penalty": 0.0}
        )
        self._args = {
            "predictor": predictor,
            "schema": schema,
            "policy": policy.model_copy(update={"recourse": naive}),
            "background": background,
            "provenance": provenance,
            "plausibility": plausibility,
        }

    def propose(self, applicant: Mapping[str, Scalar]) -> Proposal:
        return Proposal(paths=_changes_from(find_paths(applicant, **self._args).paths))  # type: ignore[arg-type]


class _DiceModel:
    """sklearn-style wrapper DiCE can call: input features in, [P(approved), P(rejected)] out.

    Derived features are recomputed inside, so DiCE only ever sees (and varies) real inputs.
    """

    def __init__(self, predictor: Predictor, schema: FeatureSchema, threshold: float) -> None:
        self._predictor = predictor
        self._schema = schema
        self._inputs = [f.name for f in schema.input_features]
        self._model_columns = [f.name for f in schema.model_features]
        self._threshold_odds = threshold / (1.0 - threshold)

    def predict_proba(self, X: pd.DataFrame) -> NDArray[np.float64]:
        frame = self._schema.compute_derived(X[self._inputs].reset_index(drop=True))
        risk = checked_predict_proba(self._predictor, frame[self._model_columns])
        risk = np.clip(risk, _RISK_EPSILON, 1.0 - _RISK_EPSILON)
        odds = (risk / (1.0 - risk)) / self._threshold_odds  # equals 1 exactly at the threshold
        rejected = odds / (1.0 + odds)  # 0.5 at the approval threshold
        return np.column_stack([1.0 - rejected, rejected])

    def predict(self, X: pd.DataFrame) -> NDArray[np.int64]:
        return (self.predict_proba(X)[:, 1] > 0.5).astype(np.int64)


class DiceBaseline:
    """DiCE counterfactuals restricted to the schema's actionable features and permitted ranges."""

    def __init__(
        self,
        *,
        predictor: Predictor,
        schema: FeatureSchema,
        policy: PolicyConfig,
        background: pd.DataFrame,
        method: str,
        plausibility: PlausibilityModel,
        limit_steps: int,
    ) -> None:
        """Build the DiCE explainer.

        Args:
            predictor: The main model.
            schema: Feature schema (actionable features and bounds).
            policy: Supplies the approval threshold, number of paths and the DiCE seed
                (``recourse.seed``).
            background: Real rows used as DiCE's data (labelled with the model's own decision).
            method: DiCE method: ``random``, ``genetic`` or ``kdtree``.
            plausibility: Supplies the observed value ranges for ``permitted_range``.
            limit_steps: DiCE's ``limit_steps_ls``: the cap on its post-hoc sparsity search. DiCE's
                own default (10000) can take over a minute for one hard applicant when a feature
                spans a wide range, so the benchmark sets an explicit, **reported** budget.

        Raises:
            BaselineDependencyError: ``dice-ml`` is not installed.
        """
        try:
            import dice_ml
        except ImportError as exc:
            raise BaselineDependencyError(
                "dice-ml is not installed; install the benchmark extra: pip install -e '.[bench]'"
            ) from exc
        self.name = f"DiCE ({method}, limit_steps={limit_steps})"
        self._limit_steps = limit_steps
        self._schema = schema
        self._policy = policy
        self._seed = policy.recourse.seed
        self._inputs = [f.name for f in schema.input_features]
        self._adapter = _DiceModel(predictor, schema, policy.decision.approval_threshold)
        data = self._to_dice_space(background[self._inputs].reset_index(drop=True))
        data[_DICE_OUTCOME] = self._adapter.predict(data)
        continuous = [f.name for f in schema.input_features if f.type is FeatureType.NUMERIC]
        self._data = dice_ml.Data(
            dataframe=data, continuous_features=continuous, outcome_name=_DICE_OUTCOME
        )
        self._model = dice_ml.Model(model=self._adapter, backend="sklearn")
        self._explainer = dice_ml.Dice(self._data, self._model, method=method)
        self._observed = plausibility.observed
        self._total = policy.recourse.max_paths

    def _permitted(
        self, applicant: Mapping[str, Scalar]
    ) -> tuple[list[str], dict[str, list[float] | list[str]]]:
        """This applicant's features to vary and permitted values, from the shared candidate logic.

        A numeric feature may range over the span of its allowed moves (and its current value); a
        binary or categorical feature may take its current value or any allowed target. Features
        with no allowed move are not varied at all.
        """
        moves = generate_candidates(self._schema, applicant, self._policy.recourse, self._observed)
        vary: list[str] = []
        ranges: dict[str, list[float] | list[str]] = {}
        for feature in self._schema.actionable_features:
            options = moves.get(feature.name, [])
            if not options:
                continue
            current = applicant[feature.name]
            vary.append(feature.name)
            if feature.type is FeatureType.NUMERIC:
                values = [float(o.to_value) for o in options] + [float(current)]
                ranges[feature.name] = [min(values), max(values)]
            elif feature.type is FeatureType.BINARY:
                # DiCE stores categorical values as text, so permitted values are text as well
                ranges[feature.name] = [str(int(bool(current))), str(int(not bool(current)))]
            else:
                ranges[feature.name] = [str(current), *[str(o.to_value) for o in options]]
        return vary, ranges

    def _to_dice_space(self, frame: pd.DataFrame) -> pd.DataFrame:
        """DiCE gets booleans as 0/1 so they behave as an ordinary two-valued feature."""
        out = frame.copy()
        for feature in self._schema.input_features:
            if feature.type is FeatureType.BINARY:
                out[feature.name] = out[feature.name].astype(int)
        return out

    def propose(self, applicant: Mapping[str, Scalar]) -> Proposal:
        query = self._to_dice_space(pd.DataFrame([dict(applicant)])[self._inputs])
        vary, ranges = self._permitted(applicant)
        if not vary:
            return Proposal(paths=[])
        try:
            # DiCE prints progress bars and messages itself; capture them so every line a benchmark
            # prints is ours (and labelled), and silence its library warnings.
            with (
                warnings.catch_warnings(),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                warnings.simplefilter("ignore")
                examples = self._explainer.generate_counterfactuals(
                    query,
                    total_CFs=self._total,
                    desired_class=0,  # class 0 = approved
                    features_to_vary=vary,
                    permitted_range=ranges,
                    random_seed=self._seed,
                    limit_steps_ls=self._limit_steps,
                    verbose=False,
                )
        except Exception as exc:  # a baseline failing on one applicant is a datum, recorded below
            if (
                _DICE_NO_RESULT in str(exc).lower()
            ):  # DiCE's way of saying it found nothing: not an error
                return Proposal(paths=[])
            return Proposal(paths=[], error=type(exc).__name__)
        final = examples.cf_examples_list[0].final_cfs_df
        if final is None or len(final) == 0:
            return Proposal(paths=[])
        paths: list[dict[str, Scalar]] = []
        for _, row in final.iterrows():
            changes: dict[str, Scalar] = {}
            for feature in self._schema.input_features:
                new, old = row[feature.name], applicant[feature.name]
                if feature.type is FeatureType.NUMERIC:
                    if abs(float(new) - float(old)) > _CHANGE_TOLERANCE:
                        integral = isinstance(old, int) and not isinstance(old, bool)
                        changes[feature.name] = (
                            int(float(new)) if integral and float(new).is_integer() else float(new)
                        )
                elif feature.type is FeatureType.BINARY:
                    if bool(int(new)) != bool(old):
                        changes[feature.name] = (
                            bool(int(new)) if isinstance(old, bool) else int(new)
                        )
                elif str(new) != str(old):
                    # DiCE returns categories as text; map back to the schema's own value
                    by_text = {str(c): c for c in feature.categories or ()}
                    changes[feature.name] = by_text.get(str(new), new)
            if changes:
                paths.append(changes)
        return Proposal(paths=paths)
