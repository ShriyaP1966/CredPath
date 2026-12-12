"""Recourse engine v0: beam search for feasible, plausible paths to approval (task T2).

``find_paths`` is a pure function: applicant, model, schema, policy and background data in,
``RecourseResult`` out. It names no feature and holds no constants of its own; every threshold,
width, penalty and limit comes from ``PolicyConfig`` and every feature rule from the schema.

How it works (details in ``core.py``):

1. **Candidates** (``candidates.py``): per actionable feature, the allowed moves (direction, bounds,
   step multiples, category transitions, observed range).
2. **Beam search**: layer *n* tries one more changed feature on each state kept from layer *n-1*,
   up to ``max_changes``. Each layer is scored with **one vectorised batch** through the
   ``Predictor``; derived features are recomputed with the safe-expression engine first.
3. **Success**: calibrated risk <= ``approval_threshold - margin``.
4. **Cost**: sum of ``cost_weight * |change| / range`` plus ``change_penalty`` per changed feature.
   Lead time is the maximum lead time of the changed (time-gated) features.
5. **Plausibility** (``plausibility.py``): states that leave the observed data range or sit too
   far from real applicants are dropped.
6. **Selection**: the cheapest path per set of changed features; the search is repeated with each
   feature of the best path forbidden to find genuinely different paths; paths that merely add
   steps to another path at no benefit are dropped as dominated; then a greedy choice charges
   ``diversity_penalty`` for features shared with paths already chosen.
7. **Presentation**: steps are ordered by lead time and grouped into a roadmap of milestones (one
   per distinct lead time, in months); result-level reason keys carry the target and search
   statistics for the "why this path" panel.

This function does **not** compute the warranty (``warranty`` stays ``None``); with ``margin: 0``
and no warranty filter it is also the naive nearest-boundary baseline. See ``robust.py`` for the
warranty-aware search. The search is fully deterministic (ties are broken by explicit ordering);
``policy.recourse.seed`` is not used here (only the DiCE benchmark baseline reads it).
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from credpath.common.config import PolicyConfig
from credpath.common.models import (
    Predictor,
    Provenance,
    RecourseResult,
    RecourseStatus,
    Scalar,
)
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.core import (
    diversified_search,
    drop_dominated,
    no_path_result,
    prepare,
    search_stats_message,
    select_paths,
    target_message,
    to_path,
    with_dominated,
)
from credpath.recourse.plausibility import PlausibilityModel


def find_paths(
    applicant: Mapping[str, Scalar],
    *,
    predictor: Predictor,
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    provenance: Provenance,
    plausibility: PlausibilityModel | None = None,
) -> RecourseResult:
    """Find up to ``policy.recourse.max_paths`` changes that get a rejected applicant approved.

    Args:
        applicant: Values of the applicant's input features (schema ``input_features``); other
            keys are ignored.
        predictor: The main model, called only through the ``Predictor`` interface.
        schema: Validated feature schema.
        policy: Validated policy.
        background: Real rows (the bundle's ``background`` sample) for plausibility.
        provenance: Model version, bundle hash and config hash to stamp on the result.
        plausibility: A prebuilt checker. Building one costs O(n_background^2), so callers
            should cache it per bundle hash; if omitted it is built here.

    Returns:
        A ``RecourseResult``: status ``feasible`` with paths, or ``no_feasible_path`` with a
        reason key. Warranty fields are ``None``; use ``find_robust_paths`` for those.

    Raises:
        ApplicantNotRejectedError: The model already approves this applicant.
        RecourseInputError: Missing/invalid applicant values or background data.
        PredictorOutputError: The predictor violated its output contract.
    """
    prepared = prepare(
        applicant,
        predictor=predictor,
        schema=schema,
        policy=policy,
        background=background,
        plausibility=plausibility,
    )
    recourse = policy.recourse
    outcome = diversified_search(
        prepared, margin=recourse.margin, predictor=predictor, schema=schema, policy=policy
    )
    kept, dropped = drop_dominated([(scored, None) for scored in outcome.pool.values()])
    outcome = with_dominated(outcome, dropped)
    pool = {scored.state.features: scored for scored, _ in kept}
    chosen = select_paths(pool, recourse.max_paths, recourse.diversity_penalty)
    if not chosen:
        return no_path_result(prepared, outcome, policy, provenance)
    return RecourseResult(
        status=RecourseStatus.FEASIBLE,
        paths=[to_path(s, recourse.change_penalty) for s in chosen],
        reason_keys=[target_message(prepared, outcome), search_stats_message(outcome)],
        margin_used=recourse.margin,
        provenance=provenance,
    )
