# CredPath Evaluation Report — `taiwan_default` (`v1`)

- **Bundle hash:** `02ab0b3d6d9588c72a095d952d664bc6fc5ec1cd4307897678db48c6ee7f1f0e`
- **Config hash:** `64c1a0c197a564d5206d9967c583cc4cd0c7008c8229b3a6e2ac726e8fdaee2b`
- **Seed:** `20261212` · **Test rows:** `6000`

## E1. Validity After Model Update (vs Separate Evaluation Ensemble)

| Method | n | Path Found | Eval Validity (95% CI) | Median Cost | Sparsity | ms |
|---|---|---|---|---|---|---|
| CredPath (Warranty) | 40 | 0.55 | 0.8773 (0.8114–0.9376) | 0.2866 | 1.6364 | 177.85 |
| Naive Nearest-Boundary | 40 | 0.55 | 0.7727 (0.6647–0.8659) | 0.102 | 1.2273 | 78.1 |

Validity difference (CredPath - Naive): **+0.1046**.

## E2. Reliability Gate (Risk-Coverage at Review Budget)

- Auto-decided coverage: **0.9** (`review_budget = 0.1`, `n = 120`)
- Confidence-only error rate: **0.1667** (CI 0.1081–0.2481)
- Confidence + Explanation error rate: **0.1667** (CI 0.1081–0.2481)

## E3. Faithfulness (Deletion Test)

- Top-5 SHAP masked mean |Δrisk|: **0.1364** (CI 0.1003–0.1749)
- Random-5 masked mean |Δrisk|: **0.0632** (CI 0.0446–0.0858)
- Advantage (top-k - random): **+0.0732** (`n=80`)

## E4. Latency and Memory

- Fast path (predict + explain, n=30): p50 = **171.26 ms**, p95 = **197.35 ms**
- Slow path (verified recourse, n=15): p50 = **188.86 ms**, p95 = **736.71 ms**
- Peak RSS memory: **227.39 MiB**

## E5. Fairness & Recourse Parity

| Attribute | Disparate Impact | EO Gap | Feasible Recourse Gap | Median Effort Gap |
|---|---|---|---|---|
| `SEX` | 0.9507 | 0.0158 | 0.2 | 0.204 |
| `EDUCATION` | 0.7841 | 0.1165 | 0.5556 | 0.1536 |
| `MARRIAGE` | 0.9616 | 0.0135 | 0.1333 | 0.0518 |
| `AGE` | 0.9453 | 0.0291 | 0.1333 | 0.018 |
