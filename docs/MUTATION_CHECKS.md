# Mutation checks run by hand

A test that cannot fail proves nothing. For important behaviour, a deliberate bug was introduced,
the tests were run, and the code was restored. This is a record of those checks; **it is not an
automated mutation-testing run** and covers only what was tried. Each row: what was broken, which
test(s) failed (so the check is real), and that the code was restored afterwards.

| Date | Area | Deliberate bug | Result |
|---|---|---|---|
| 2026-12-10 | T2 candidates | "decrease only" allowed raising a value | property test `test_every_returned_path_obeys_the_schema_and_flips_the_decision` failed on the direction check; restored |
| 2026-12-10 | T5 noise model | relative sigma computed from the feature's range instead of its value | `test_relative_noise_is_a_fraction_of_the_value_not_of_the_range` failed; restored |
| 2026-12-10 | T5 warranty | model-shift approval used `>=` instead of `<=` | `test_model_shift_validity_matches_an_independent_count` failed; restored |
| 2026-12-10 | dominance filter | `drop_dominated` returned its input unchanged | 5 tests in `test_dominance.py` failed (including the reported case); restored |
| 2026-12-10 | derived values | the vectorised recompute multiplied results by 1.05 | the new independent derived-value check (unit test) and the property test both failed; restored |
| 2026-12-10 | architecture doc guard | `ml/` marked "built" in the status table | `test_architecture_doc.py` failed (2 tests); restored |
| 2026-12-11 | API contract checks | ten deliberate API defects injected by a tampering client (wrong status, unregistered key, prose in params, unrounded cost, missing warranty, wrong step names, prose error body, 422 without the field, decisions forgetting the recourse, OpenAPI without the route) | the contract check reported a problem for each of the ten (`test_the_contract_catches_each_defect`) |
| 2026-12-11 | bundle adapter firewall | `from_bundle` made to read `bundle.stability_ensemble` via `getattr` | 3 tests failed (extras tripwire, full recourse run, static scan); restored |

**Not done:** mutation checks on `plausibility.py`, `candidates.py` step/bound arithmetic,
`robust.py` margin widening, `output.py` rounding, and `evaluation.py` statistics. These are good
targets for the lead's own review (see `docs/REVIEW_GUIDE.md`): break one, run its tests, confirm a
failure.
