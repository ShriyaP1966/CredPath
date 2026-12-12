# ADR 0005: Dominated paths are dropped and the search looks for different feature sets

* Status: Accepted by the lead, 2026-12-10, after a tester reported a path that was another path plus
  one tiny extra step.

## Context
The search returns the cheapest path per set of changed features. Two failure modes appeared in
review: (1) a path that contains every step of another path but costs more and earns no higher
warranty is noise to the person reading the list; (2) the `low_warranty` fallback picked paths by
warranty alone and ignored diversity, so it surfaced near-duplicates.

## Decision
* **Dominance filter.** Path B is dropped when another path's steps (same feature, same target value)
  are a strict subset of B's, that path costs no more, and its warranty is no lower (always true
  when no warranty is computed, since every feasible path already meets the target). A superset that
  earns a *higher* warranty is a real trade-off and is kept.
* **Different feature sets on purpose.** After the cheapest path is found, the search is repeated once
  per feature of that path with that feature forbidden, adding genuinely different candidates to the
  pool. `recourse.diversity_penalty = 0` switches this off.
* **Selection.** When the target is reached: cheapest first with a per-shared-feature penalty. When
  not (`low_warranty`): best warranty first, then least overlap, then warranty, then cost.
* The number of paths dropped is reported as `dominated` in `recourse.reason.search_stats`.

## Consequences
* Cleaner lists, a little more search work (latency still well inside the budget on the test model).
* The `low_warranty` list is no longer sorted by warranty; only its first entry is the best.
* **Measured effect is modest on the synthetic model**: shared features per pair of paths 1.00 without
  and 1.02 with the diversity search, because one feature (`balance`) is in almost every feasible
  path. Re-measure on the real model before presenting diversity as a strength.

## Alternatives considered
* Determinantal or MMR-style diversity: more machinery than the evidence justifies.
* Plain top-k by warranty: what the `low_warranty` fallback did before, and what surfaced the reported
  near-duplicate.
