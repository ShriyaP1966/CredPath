# Explanations and the Reliability Gate (`xai/`)

Owner: Member 3. Consumers: Member 4 (API), Member 2 (labels/reasons), Member 1 (audit records).
Contracts used: `Explanation`, `Attribution`, `Reliability`, `KeyedMessage`
(`src/credpath/common/models.py`).

## What is produced

`credpath.xai.explain_applicant(...)` returns one contract `Explanation` for one applicant:

| Field | Content |
|---|---|
| `attributions` | Top `xai.top_k` features with their contribution, largest absolute first |
| `lime_weights` | Mean local-surrogate weight per feature (same `xai.top_k`) |
| `agreement` | Top-k overlap between native attributions and the surrogate, in `[0, 1]` |
| `reliability` | `{score, stable}` from the Reliability Gate |
| `reason_keys` | Empty when `stable` is true; keyed `KeyedMessage` entries when unstable (see `contracts/emitted_keys_xai.json`) |

Attributions name **schema features** (never index positions), so M2 can render
`feature.<NAME>.label` and M1 can reuse them in an audit record.

## Attribution methods

### 1. Native TreeSHAP (LightGBM)

`shap_attributions` calls `Predictor.contributions` (LightGBM `pred_contrib`), which is exact
TreeSHAP in **log-odds** space (verified to match `shap.TreeExplainer` in tests). Values must
never be added directly to calibrated probabilities, which is why reliability checks compare
feature ranks/top-k sets rather than raw magnitudes.

### 2. Occlusion fallback (any `Predictor`)

If a model has no native `contributions` (`Predictor.supports_contributions is False`),
`occlusion_attributions` replaces each feature with values drawn from `background`:
`risk(row) - mean(risk(row with that feature replaced))`, using `xai.lime_num_samples` draws and
seed `xai.lime_seeds[0]`.

### 3. Local surrogate (LIME)

`local_surrogate_weights` fits a deterministic weighted ridge regression (`alpha=1.0`, kernel
width `sqrt(n_features) * 0.75`) over `xai.lime_num_samples` binary masks per seed in
`xai.lime_seeds`. Absent numeric features use the background mean and absent categorical features
draw from real background rows (supporting mixed numeric and string categorical schemas).

## Reliability Gate (`reliability.py`)

For each decision, five scale-free signals are extracted:

1. `margin`: `|risk - decision.approval_threshold|`
2. `seed_stability`: mean pairwise top-k overlap across `xai.lime_seeds`
3. `method_agreement`: top-k overlap between native attributions and the mean local surrogate
4. `ensemble_disagreement`: fraction of `stability_ensemble` models whose binary decision differs
5. `ensemble_stability`: mean top-k overlap between the main model and `stability_ensemble`

At train time, `fit_reliability_meta` trains a logistic regression meta-model on up to
`reliability.train_rows` validation rows to predict whether the automated decision is wrong, picks
a cutoff matching `reliability.review_budget`, and exports plain JSON to `reliability_meta.json`
(no pickle). At inference, `score = 1.0 - error_risk` and `stable = (error_risk <= cutoff)`.

## Limits (state these wherever explanations are shown)

- Attributions measure **model behaviour**, not causal effects.
- Local surrogates approximate behaviour only around one point; `Explanation.agreement` surfaces disagreement.
- Reliability flags instability as a review diagnostic; on `taiwan_default/v1` (E2), it did not lower auto-decided error rate below confidence margin alone (`reports/metrics.json`).
- Fairness and recourse parity are audited separately (E5), never inferred from SHAP.

## Usage

```python
from pathlib import Path
from credpath.ml.bundle import load_bundle
from credpath.xai.explain import explain_applicant

bundle = load_bundle(Path("artifacts/taiwan_default/v0"))
explanation = explain_applicant(
    predictor=bundle.main_model,
    applicant=bundle.background.iloc[[0]],
    schema=bundle.schema,
    policy=bundle.policy,
    background=bundle.background,
    stability_ensemble=bundle.stability_ensemble,
    reliability_meta=bundle.reliability_meta,
)
```
