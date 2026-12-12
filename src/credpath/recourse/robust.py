"""Warranty-aware recourse search (task T5): paths that stay valid under retraining and noise.

``find_robust_paths`` runs the same search as ``find_paths`` and then stamps every candidate with
its Recourse Warranty (see ``warranty.py``: *robustness under an assumed noise model*, never a
guarantee). If no candidate reaches ``policy.warranty.min_warranty`` the *search* margin is widened
by ``recourse.margin_step`` and the search repeated, up to ``recourse.margin_max`` (the cost cap
applies throughout). Outcome:

* ``feasible``: at least one path reaches the target. Only paths that reach it are returned.
* ``low_warranty``: paths exist but none reaches the target even at the widest margin. The paths
  found at that margin are returned with the best-warranty path first, followed by alternatives
  chosen to differ from it. ``reason_keys[0]`` is the keyed message
  ``recourse.status.low_warranty`` with the target and the best warranty reached.
* ``no_feasible_path``: nothing flips the decision at all.

**Fixed warranty bar.** The warranty is always measured against the base approval bar
``approval_threshold - recourse.margin``; only the search margin widens. A path that lands exactly
on its bar is approved by about half of the retrained models, however the bar is set, so judging
each path against its own widened bar would make widening pointless. Searching with extra margin
while measuring against the base bar is what turns headroom into robustness.

The result is deterministic. Results can be cached by :func:`recourse_cache_key`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pandas as pd

from credpath.common.config import PolicyConfig, RecoursePolicy
from credpath.common.errors import RecourseInputError
from credpath.common.hashing import canonical_hash
from credpath.common.models import (
    KeyedMessage,
    Predictor,
    Provenance,
    RecourseResult,
    RecourseStatus,
    Scalar,
    Warranty,
)
from credpath.common.schema_models import FeatureSchema
from credpath.recourse.core import (
    Scored,
    SearchOutcome,
    diversified_search,
    drop_dominated,
    no_path_result,
    prepare,
    search_stats_message,
    select_by_warranty,
    select_paths,
    target_message,
    to_path,
    with_dominated,
)
from credpath.recourse.keys import KEY_REASON_MARGIN_WIDENED, KEY_STATUS_LOW_WARRANTY
from credpath.recourse.plausibility import PlausibilityModel
from credpath.recourse.warranty import compute_warranties

# Tolerance when deciding whether the next margin still fits under margin_max.
_MARGIN_TOLERANCE = 1e-12


def margin_schedule(recourse: RecoursePolicy) -> list[float]:
    """Margins to try: ``margin``, ``margin + step``, ... never above ``margin_max``."""
    margins: list[float] = []
    k = 0
    while True:
        value = recourse.margin + k * recourse.margin_step
        if value > recourse.margin_max + _MARGIN_TOLERANCE:
            return margins
        margins.append(min(value, recourse.margin_max))
        k += 1


def recourse_cache_key(
    applicant: Mapping[str, Scalar], schema: FeatureSchema, provenance: Provenance
) -> str:
    """Cache key for a recourse result: input hash + bundle hash + config (policy) hash.

    Only the schema's input features count, so extra keys in ``applicant`` do not change the key.
    The caller (API layer) owns the cache; this module keeps no state.
    """
    inputs = {f.name: applicant[f.name] for f in schema.input_features if f.name in applicant}
    return canonical_hash(
        {
            "input": canonical_hash(inputs),
            "bundle": provenance.bundle_hash,
            "config": provenance.config_hash,
        }
    )


def _modified_inputs(
    entries: Sequence[Scored], base: Mapping[str, Scalar], schema: FeatureSchema
) -> pd.DataFrame:
    rows = []
    for entry in entries:
        row = dict(base)
        for change in entry.state.changes:
            row[change.feature] = change.to_value
        rows.append(row)
    return pd.DataFrame(rows, columns=[f.name for f in schema.input_features])


def find_robust_paths(
    applicant: Mapping[str, Scalar],
    *,
    predictor: Predictor,
    ensemble: Sequence[Predictor],
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    provenance: Provenance,
    plausibility: PlausibilityModel | None = None,
) -> RecourseResult:
    """Find paths to approval and stamp each with its Recourse Warranty.

    Args:
        applicant: Values of the applicant's input features.
        predictor: The main model (decides approval; used for the noise component).
        ensemble: The warranty ensemble (K models); same input and calibrated output as
            ``predictor``.
        schema: Validated feature schema.
        policy: Validated policy (warranty target, margins, noise samples, seeds).
        background: Real rows for plausibility.
        provenance: Stamped on the result.
        plausibility: A prebuilt checker; cache it per bundle hash.

    Returns:
        A ``RecourseResult`` with ``warranty`` filled on every path. See the module docstring for
        the three statuses.

    Raises:
        ApplicantNotRejectedError: The model already approves this applicant.
        RecourseInputError: Invalid applicant, background data or an empty ensemble.
        PredictorOutputError: A model violated the Predictor output contract.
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
    target_warranty = policy.warranty.min_warranty
    last: tuple[SearchOutcome, list[tuple[Scored, Warranty]]] | None = None

    for margin in margin_schedule(recourse):
        outcome = diversified_search(
            prepared, margin=margin, predictor=predictor, schema=schema, policy=policy
        )
        if not outcome.pool:
            if last is None:
                return no_path_result(prepared, outcome, policy, provenance)
            break  # a wider margin cannot make an infeasible search feasible
        entries = sorted(
            outcome.pool.values(), key=lambda s: (s.state.cost, s.risk, s.state.sort_key)
        )
        warranties = compute_warranties(
            _modified_inputs(entries, prepared.base, schema),
            schema=schema,
            predictor=predictor,
            ensemble=ensemble,
            policy=policy,
            margin=recourse.margin,  # fixed base bar: widening the SEARCH margin adds headroom
        )
        scored_all: list[tuple[Scored, Warranty | None]] = list(
            zip(entries, warranties, strict=True)
        )
        kept, dropped = drop_dominated(scored_all)
        outcome = with_dominated(outcome, dropped)
        scored = [(entry, w) for entry, w in kept if w is not None]
        last = (outcome, scored)
        qualified = {e.state.features: e for e, w in scored if w.value >= target_warranty}
        if qualified:
            by_features = {e.state.features: w for e, w in scored}
            chosen = select_paths(qualified, recourse.max_paths, recourse.diversity_penalty)
            reasons = [target_message(prepared, outcome), search_stats_message(outcome)]
            if margin > recourse.margin:
                reasons.append(
                    KeyedMessage(
                        key=KEY_REASON_MARGIN_WIDENED,
                        params={"start_margin": recourse.margin, "margin": margin},
                    )
                )
            return RecourseResult(
                status=RecourseStatus.FEASIBLE,
                paths=[
                    to_path(c, recourse.change_penalty, by_features[c.state.features])
                    for c in chosen
                ],
                reason_keys=reasons,
                margin_used=margin,
                provenance=provenance,
            )

    if last is None:  # unreachable: the schedule always has at least the starting margin
        raise RecourseInputError("no margin could be searched")
    outcome, scored = last
    best = select_by_warranty(scored, recourse.max_paths, recourse.diversity_penalty)
    return RecourseResult(
        status=RecourseStatus.LOW_WARRANTY,
        paths=[to_path(e, recourse.change_penalty, w) for e, w in best],
        reason_keys=[
            KeyedMessage(
                key=KEY_STATUS_LOW_WARRANTY,
                params={
                    "min_warranty": target_warranty,
                    "best_warranty": best[0][1].value,
                    "margin": outcome.margin,
                },
            ),
            target_message(prepared, outcome),
            search_stats_message(outcome),
        ],
        margin_used=outcome.margin,
        provenance=provenance,
    )
