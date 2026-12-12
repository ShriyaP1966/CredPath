# Recourse Warranty: what it measures, how, and how to word it

**Wording rule (team decision, 2026-12-10).** The warranty is **robustness under an assumed noise
model**. Say that, or "estimated robustness". **Never** write "guarantee", "guaranteed", "certain",
"will still be approved" or a bare percentage without its confidence interval. This applies to the
README, UI text, slides, the demo script and answers to judges.

Approved explainer sentence:

> The warranty is the share of retrained models, and of noisy copies of the applicant's inputs
> under our assumed noise model, for which this exact path is still approved. It is an estimate
> with a confidence interval, not a guarantee.

## What is computed

For a path, take the applicant **after** applying it (the *modified applicant*) and the approval bar
`approval_threshold - margin` (both from `configs/policy.yaml`):

| Quantity | Definition |
|---|---|
| `model_shift_validity` | Share of the K warranty-ensemble models whose calibrated risk for the modified applicant is at or below the bar. The ensemble is bootstrap resamples of the training data with small hyperparameter jitter: a proxy for "the lender retrains the model". |
| `noise_validity` | Share of N noisy copies of the modified applicant that the **main** model approves at the same bar, under the noise model below, at the same bar. |
| `value` (the warranty) | `min(model_shift_validity, noise_validity)`. |
| `ci_low`, `ci_high` | Wilson score interval (level `warranty.confidence_level`) on the component that attains the minimum. It reflects sampling uncertainty only. |
| `n_models`, `n_noise` | K and N actually used. |

Everything is deterministic: noise draws are seeded from `warranty.seed` and a hash of the modified
applicant, so the same applicant always gets the same warranty.

## The assumed noise model (an assumption, not a measurement)

The schema says how much each numeric feature may be mis-measured (`measurement_noise` in
`configs/schemas/<dataset>.schema.yaml`). We **assume** that error is:

* **Gaussian**, centred on the reported value, **independent** between features;
* with standard deviation (sigma):
  * `kind: absolute`: `sigma = value`, in the feature's own units;
  * `kind: relative`: `sigma = value * |x|`, where `x` is the feature's current value **for this
    applicant**. `value` is a fraction of the applicant's own value. It is **not** a fraction of the
    feature's range (`bounds.max - bounds.min`).

Worked example, `balance` with `{kind: relative, value: 0.05}` and bounds 0 to 1,000,000:

| Reported balance | sigma (value times fraction) | Range-based (wrong) |
|---|---|---|
| 200,000 | 10,000 | 50,000 |
| 20,000 | 1,000 | 50,000 |
| 0 | 0 | 50,000 |

Rules applied to every noisy copy:

1. **Every numeric input feature that declares `measurement_noise` is perturbed**, whether or not
   the path changes it, and whether it is mutable or immutable.
2. Perturbed values are **clipped to the feature's schema bounds**.
3. Features without declared noise (categorical, binary, anything undeclared) are left exact.
4. **Derived features are recomputed** from the perturbed inputs with the safe-expression engine.
5. The main model then scores the copy.

Because the noise is assumed, the number is only as good as the declared `measurement_noise`
values. If real measurement error differs (heavy tails, correlated errors, drift), the true
robustness differs. State this whenever the number is shown.

## Searching for robust paths

`find_robust_paths` (in `src/credpath/recourse/robust.py`):

1. Search at `recourse.margin`; compute the warranty of every candidate path.
2. Keep paths with warranty at or above `warranty.min_warranty`. If there are any, return up to
   `recourse.max_paths` of them (status `feasible`).
3. Otherwise widen the margin by `recourse.margin_step` (never above `recourse.margin_max`, and the
   `recourse.cost_cap` still applies) and repeat.
4. If no margin reaches the target, return the paths found at the widest margin reached, best
   warranty first and then alternatives chosen to differ from it (status `low_warranty`). The first reason key is then the keyed message
   `recourse.status.low_warranty` with `min_warranty`, `best_warranty` and `margin`, so the UI can
   state it clearly. If nothing flips the decision at all: `no_feasible_path`.

**The warranty bar does not move.** The warranty is always measured against the *base* approval
bar, `approval_threshold - recourse.margin`. Only the **search** margin widens. This matters: a path
that lands exactly on its bar is approved by about half of the retrained models, however the bar is
set, so judging each path against its own widened bar would leave the warranty near 0.5 and make
widening pointless. Searching with extra margin while measuring against the base bar is what turns
headroom into robustness. On the synthetic test model the mean warranty of the cheapest path rose
from about 0.44 to 0.60 to 0.72 as the search margin went from 0 to 0.04 to 0.10 (illustration
only; the benchmark numbers come from `make bench-recourse`).

`margin_used` on the result is the search margin of the returned paths.

## Which paths are shown

* **Dominated paths are dropped.** A path that contains every step of another path (same feature,
  same target value) but costs at least as much and earns a warranty that is no higher adds
  nothing and is removed. A path that adds a step *and* earns a higher warranty is a genuine
  trade-off and is kept. Without warranties (plain search) every path already meets the target,
  so extra steps are redundant and are dropped.
* **Different feature sets are searched for on purpose.** After the cheapest path is found, the
  search is repeated once per feature of that path with that feature forbidden. Each repeat can
  only find paths that do not use it. Switched off when `recourse.diversity_penalty` is 0.
* **Choosing among them.** When the target is reached, paths are picked cheapest first with a
  penalty of `recourse.diversity_penalty` per feature shared with paths already chosen. When it is
  not (`low_warranty`), the best warranty comes first and each further pick minimises shared
  features, then maximises warranty, then minimises cost.
* How many paths come back depends on what exists. On the synthetic test model one feature
  (`balance`) is in nearly every feasible path, so alternatives often share it, and some
  applicants get a single path. The result's `search_stats` message reports how many paths were
  dropped as `dominated`.

## Limits to state honestly

* The ensemble is a proxy for retraining, not the lender's actual next model.
* The noise model is assumed (above).
* The interval covers Monte-Carlo and ensemble-size uncertainty, not model misspecification.
* Public/synthetic data only; a decision-support prototype, not a certified product.
* We do not claim to have invented robust recourse (see the research credit in the rules).

## What the model bundle must provide (Member 3)

See `docs/bundle-format.md`, section "Warranty ensemble requirements". The critical point:
every ensemble member must return **calibrated** risk on the same scale as the main model, because
the approval bar is applied to each member's output.
