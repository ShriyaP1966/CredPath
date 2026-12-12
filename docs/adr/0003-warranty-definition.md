# ADR 0003: What the Recourse Warranty is, how it is measured, and how it is worded

* Status: Accepted by the lead, 2026-12-10. The `Warranty` model is a contract (producer Member 1;
  consumers Members 2, 3, 4). The noise-model clarification is awaiting Member 3's confirmation.
* Full description: `docs/warranty.md`.

## Context
The headline feature is a number attached to each recourse path saying how likely it is to keep
working. It must be defined precisely enough to be computed, benchmarked fairly and shown honestly.

## Decision
* `model_shift_validity`: share of the K warranty-ensemble models (bootstrap resamples with
  hyperparameter jitter) that approve the modified applicant at the **base** bar
  `approval_threshold - recourse.margin`.
* `noise_validity`: share of N noisy copies of the modified applicant that the main model approves at
  the same bar. Noise is an **assumption**: Gaussian, independent per feature; `absolute` sigma is the
  declared value, `relative` sigma is the declared fraction **of the applicant's own value** (not of
  the feature's range). Every numeric input feature that declares noise is perturbed, clipped to its
  bounds, with derived features recomputed.
* `warranty = min(model_shift_validity, noise_validity)`, with a Wilson interval on the binding
  component. Seeds come from the policy and a hash of the modified applicant, so reruns are identical.
* **The bar does not move.** When no path reaches `min_warranty`, only the *search* margin widens.
  Measuring each path against its own widened bar was tried first and was wrong: a path that sits on
  its bar is approved by about half of any retrained models, so widening changed nothing.
* **Wording rule:** "robustness under an assumed noise model", an estimate with a confidence
  interval. Never "guarantee". `low_warranty` is a keyed message carrying the target and the best
  warranty reached.
* The evaluation ensemble used for benchmarks must be a different set of models from the warranty
  ensemble.

## Consequences
* The number is only as good as the declared noise and the ensemble as a proxy for retraining; both
  are stated wherever it is shown.
* Against a step-like model, warranty plateaus as noise grows (about half the copies land on each side
  of a cutoff). This is a property of the model, not a defect, and is worth explaining to judges.
* Ensemble members must return calibrated risk on the main model's scale (requirement for Member 3).
* Measured against the synthetic model only so far; real behaviour is unknown until the real bundle
  arrives.

## Alternatives considered
* A single closed-form robustness bound: needs model structure we do not assume.
* Evaluating each path at its own search margin: rejected, see above.
* Reporting only model-shift or only noise robustness: each alone misses a failure mode the plan
  cares about.
