# Model Card — CredPath Credit Risk & Explanation Layer

**Scope:** Decision-support prototype built on **REAL public datasets** (`taiwan_default`, `german_credit`). Not a certified compliance product or a live lending system.

## 1. Limitations & Threat Notes (Read First)

1. **Calibration tail behaviour:** Isotonic calibration can output exactly `0` or `1`; read those as **"below about 1%"** and **"above about 99%"**.
2. **Warranty is an assumption-based estimate, not a guarantee:** The Recourse Warranty measures robustness under an assumed noise model (`relative: 0.05` independent Gaussian error on `BILL_AMT1`/`PAY_AMT1`) and `K=20` bootstrap resamples. Correlated shocks, heavy tails, or external concept drift are not captured.
3. **No causal guarantees:** Recourse paths satisfy schema mutability, bounds, lead times, and kNN plausibility against `background.parquet`, not real-world causal interventions.
4. **Reliability Gate parity with confidence-only on Taiwan Credit:** On `taiwan_default/v1` (E2), adding explanation agreement signals alongside confidence margin did not reduce auto-decided error rate below confidence-only at `review_budget = 0.10`; explanation instability serves as a review diagnostic rather than a stand-alone accuracy gain.
5. **Protected-attribute blinding is insufficient:** Excluding `SEX`, `EDUCATION`, `MARRIAGE`, and `AGE` from model inputs does not remove subgroup disparities (see E5 in `reports/metrics.json`) due to correlated financial features.
6. **Threat — Model extraction via recourse/explanation queries:** Repeated boundary/recourse queries can approximate decision boundaries; mitigated by API rate limits and `api_guard.output_decimals` response rounding.
7. **Threat — Explanation manipulation & LIME/SHAP fooling:** Correlated or out-of-distribution inputs can cause SHAP and local surrogate rankings to diverge or appear stable on OOD manifolds (Slack et al., 2020); mitigated partly by kNN plausibility filtering and Reliability Gate flagging, though not an adversarial proof.
8. **Threat — Tampered model bundles:** Mitigated by SHA-256 verification of every file against `manifest.json` before loading, strict LightGBM text and JSON formats only, and rejecting `.pkl`/`.joblib`/`.pt` files.

## 2. Intended Use & Users

- **Intended use:** Assist credit-risk analysts and compliance reviewers at NBFCs/digital lenders by pairing an automated credit-risk score with (a) native TreeSHAP + local surrogate explanations, (b) a Reliability Gate for routing uncertain/unstable cases to human review, and (c) feasible recourse paths stamped with a **Recourse Warranty** and Wilson CIs.
- **Out-of-scope / misuse:** Direct automated loan rejection without human oversight, deployment on real borrower PII without fresh calibration and legal review, or treating warranty numbers as approval guarantees.

## 3. Model Architecture & Ensembles

- **Primary model (`taiwan_default/v1`, REAL public data):** LightGBM binary classifier (`120` trees, `num_leaves=31`, `learning_rate=0.05`) predicting adverse outcome (`default_payment_next_month = 1`, lower is safer), calibrated per model via validation-fitted isotonic regression (`calibration.json`, plain JSON, no pickle).
- **Protected attributes excluded:** `SEX`, `EDUCATION`, `MARRIAGE`, `AGE` (and `ID`) are removed from `schema.model_features` and used only in the E5 fairness audit.
- **Secondary swap model (`german_credit/v1`, REAL public data):** LightGBM (`60` trees, `num_leaves=15`) trained on the same pipeline via config and schema only (`personal_status_sex`, `age_years`, `foreign_worker` excluded from model inputs).
- **Ensembles (`artifacts/taiwan_default/v1/`):**
  - `warranty_ensemble`: `K=20` bootstrap + hyperparameter-jittered models on `train` (`seeds 1000..1019`), per-model isotonic calibration on `validation`.
  - `stability_ensemble`: `5` bootstrap + jitter models (`seeds 3000..3004`) for explanation stability.
  - `evaluation_ensemble`: `20` separate models (`seeds 2000..2019`) trained on `train + validation` with out-of-bag calibration, used strictly for E1 post-update validity benchmarks.
- **Reliability Gate (`reliability_meta.json`):** Logistic regression trained on `2,000` validation rows (`policy.reliability.train_rows`) using `[margin, seed_stability, method_agreement, ensemble_disagreement, ensemble_stability]`, thresholded at `review_budget = 0.10`.

## 4. Measured Performance (`reports/metrics.json`, `taiwan_default/v1`, REAL public data)

All E1–E5 benchmark numbers (including validity-after-update, confidence intervals, deletion faithfulness, latency, memory RSS, and fairness/Recourse Parity) are generated directly into `reports/metrics.json` and `reports/report.md` by `python scripts/make_report.py`.

- **Validation discrimination & calibration:**
  - `taiwan_default/v1`: `AUC = 0.7922`, `Brier (raw) = 0.1338`, `Brier (calibrated) = 0.1322`.
  - `german_credit/v1`: `AUC = 0.7623`, `Brier (raw) = 0.1730`, `Brier (calibrated) = 0.1591`.
