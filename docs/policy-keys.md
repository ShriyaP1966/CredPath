# policy.yaml keys (contracts v0.1)

`configs/policy.yaml` is the **only** place thresholds, margins, sizes, seeds, budgets and
percentiles may live. Code reads them through `credpath.common.config.PolicyConfig`, which has no
defaults, so a missing key is an error rather than a silent fallback. This page lists each key
and what it means; it deliberately lists **no values** (the YAML is the single source, and the
suggested starting values there are tuned on the validation split, never on test).

A test (`tests/unit/test_policy.py`) fails if a key exists in the model but not in this table,
or vice versa. Adding a key is an additive contract change: update the model, the YAML, this
table and `contracts/CHANGELOG.md` in one PR.

| Key | Meaning | Constraint | Used by |
|---|---|---|---|
| `decision.approval_threshold` | Calibrated-risk threshold. An applicant is approved when risk <= threshold - margin. | 0 < x < 1 | api, recourse, xai |
| `recourse.margin` | Initial safety margin below the threshold that a recourse path must reach. | 0 <= x <= margin_max | recourse |
| `recourse.margin_step` | How much the margin widens on each warranty-aware retry. | > 0 | recourse |
| `recourse.margin_max` | Largest margin the search may use; must stay below the approval threshold. | 0 <= x < approval_threshold | recourse |
| `recourse.max_paths` | Number of paths returned per applicant. | >= 1 | recourse, api |
| `recourse.max_changes` | Most features a single path may change. | >= 1 | recourse |
| `recourse.beam_width` | Candidates kept per beam-search layer. | >= 1 | recourse |
| `recourse.max_step_multiples` | Largest change per feature, as a multiple of that feature's schema `step`. | >= 1 | recourse |
| `recourse.change_penalty` | Lambda: cost added for every changed feature (favours sparse paths). | >= 0 | recourse |
| `recourse.cost_cap` | Paths costing more than this are discarded. | > 0 | recourse |
| `recourse.diversity_penalty` | Penalty for sharing features with an already selected path. A value above 0 also switches on the search for genuinely different feature sets (one extra search per feature of the best path, with that feature forbidden) and diversity-aware ordering of `low_warranty` paths; 0 switches all of that off. | >= 0 | recourse |
| `recourse.seed` | Seed for any randomness in the search; same input + seed gives identical output. The search itself is fully deterministic and does not read it; it is used only to seed the DiCE benchmark baseline (`credpath.recourse.baselines`). | >= 0 | recourse |
| `recourse.time_budget_seconds` | Latency budget for full verified recourse (search + warranty); checked by `make bench-latency`. | > 0 | recourse, api |
| `plausibility.knn_k` | Number of nearest real applicants used for the plausibility distance. | >= 1 | recourse |
| `plausibility.radius_percentile` | Candidates farther from real data than this percentile of background distances are rejected. | 0 < x <= 100 | recourse |
| `warranty.min_warranty` | Target warranty (robustness under the assumed noise model). Below it the search widens the margin; if still below at `recourse.margin_max`, status is `low_warranty` and the best paths are returned with the keyed message `recourse.status.low_warranty`. | 0 <= x <= 1 | recourse |
| `warranty.n_noise` | Number of noisy copies (Gaussian noise from the schema's `measurement_noise`, see `docs/warranty.md`) used for `noise_validity`. | >= 1 | recourse |
| `warranty.confidence_level` | Level of the Wilson confidence interval on the warranty. | 0 < x < 1 | recourse |
| `warranty.seed` | Seed for the noise samples (combined with a hash of the modified applicant, so reruns are identical). | >= 0 | recourse |
| `ensemble.warranty_size` | K: number of models in the warranty ensemble (bootstrap + hyperparameter jitter). | >= 1 | ml |
| `ensemble.evaluation_size` | Number of models in the separate evaluation ensemble used only for E1. Must be a different set of models from the warranty ensemble. | >= 1 | ml, recourse (benchmarks) |
| `ensemble.stability_size` | Number of bootstrap models used by the explanation-stability check. | >= 1 | ml, xai |
| `xai.lime_num_samples` | Perturbation samples per LIME run. | >= 1 | xai |
| `xai.lime_seeds` | One LIME run per seed; disagreement across seeds feeds the reliability score. | non-empty list of ints | xai |
| `xai.top_k` | Number of most important features that SHAP and LIME are compared on when computing their agreement, and that are shown as reasons. Must not exceed the number of model features (checked by the explanation code, not here). | >= 1 | xai |
| `reliability.train_rows` | Number of rows used to train the Reliability meta-model (the small model that scores how stable an explanation is). Must not exceed the rows available for it (checked by the training code, not here). | >= 1 | xai |
| `reliability.review_budget` | Share of decisions the lender can afford to send to human review. | 0 <= x <= 1 | xai, api |
| `api_guard.output_decimals` | Decimal places responses are rounded to (extraction guard). | >= 0 | api |

Sections owned by other members (`ensemble`, `xai`, `reliability`, `api_guard`) were drafted by
Member 1 from the plan documents so the file has one shape; their owners may amend them before
the G0 freeze, after which changes go through the contract-change process.
