# Dataset Card — CredPath Public Benchmarks

All data in CredPath is **REAL public benchmark data** fetched deterministically via `ucimlrepo` with no login required (`python -m credpath.ml.data --dataset <id>`). No real customer or personal financial data is ever collected or used.

## 1. Limitations & What We Do Not Claim (Read First)

- **Not modern live lending data:** Taiwan Credit reflects 2005 Taiwanese credit-card holders and German Credit reflects a small legacy Statlog sample (`1,000` rows); neither represents modern Indian NBFC/MFI borrower distributions.
- **Undocumented category codes (`taiwan_default`):** `EDUCATION` (`0..6`) and `MARRIAGE` (`0..3`) contain undocumented codes (`0`, `5`, `6`) alongside documented codes; preserved verbatim and flagged with `small_sample_warning` when subgroup `n < 30`.
- **Repayment status scale (`taiwan_default`):** `PAY_0..PAY_6` include `-2` (no consumption) and `0` (revolving credit) beyond the `-1, 1..9` scale described on the UCI page.
- **Small sample size (`german_credit`):** Only `1,000` rows total (`200` test rows), yielding wide subgroup confidence intervals; used strictly to verify CredPath's zero-code-change schema swap and fairness pipeline.
- **Legacy encoded attributes (`german_credit`):** Codes (`A11..A202`) are anonymized legacy Statlog encodings, and `personal_status_sex` bundles marital status and sex into a single attribute (`A91..A94`).
- **What we do not claim:** We do **not** claim regulatory compliance, certification, causal recourse validity, or readiness for live credit underwriting without fresh local data and legal review. Confirm exact UCI license terms (CC BY 4.0 listed on UCI ML Repository) before redistribution.

---

## 2. Primary Dataset: Taiwan Credit (`taiwan_default`)

- **Source:** UCI Machine Learning Repository — *Default of Credit Card Clients* (`ucimlrepo` ID `350`, <https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients>).
- **Size & balance:** `30,000` rows, `0` missing values, `23` original features + `ID` + target `default_payment_next_month` (`1 = default`, `22.12%` positive rate).
- **Splits (`seed = 20261212`, stratified `60/20/20`):**
  - `train`: `18,000` rows (`0.2212` positive)
  - `validation`: `6,000` rows (`0.2212` positive)
  - `test`: `6,000` rows (`0.2212` positive)
- **Schema mapping (`configs/schemas/taiwan_default.schema.yaml`):**
  - `ID` (`role: id`, excluded)
  - Protected (`role: protected`, excluded from model inputs, used only in E5): `SEX`, `EDUCATION`, `MARRIAGE`, `AGE`
  - Model inputs (`20` features): `LIMIT_BAL`, `PAY_0..PAY_6`, `BILL_AMT1..BILL_AMT6`, `PAY_AMT1..PAY_AMT6`, plus derived `utilization = BILL_AMT1 / LIMIT_BAL`
  - Actionable in recourse (`3`): `BILL_AMT1` (`mutable`, decrease), `PAY_AMT1` (`mutable`, increase), `PAY_0` (`time_gated`, `3` months, decrease)

---

## 3. Secondary Dataset: Statlog German Credit (`german_credit`)

- **Source:** UCI Machine Learning Repository — *Statlog (German Credit Data)* (`ucimlrepo` ID `144`, <https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data>).
- **Size & balance:** `1,000` rows, `20` features (`7` numeric, `13` categorical/binary), target `credit_risk` (`2 = Bad`, `30.0%` positive rate). Synthetic deterministic `applicant_id` (`1..1000`) is added on load.
- **Splits (`seed = 20261212`, stratified `60/20/20`):** `train = 600`, `validation = 200`, `test = 200` (`0.30` positive rate each).
- **Schema mapping (`configs/schemas/german_credit.schema.yaml`):**
  - Protected (`role: protected`, excluded from model inputs): `personal_status_sex` (`Attribute9`), `age_years` (`Attribute13`), `foreign_worker` (`Attribute20`)
  - Actionable (`4`): `checking_status` (`mutable`), `duration_months` (`mutable`), `credit_amount` (`mutable`), `savings_status` (`time_gated`, `3` months); derived `monthly_payment_est = credit_amount / duration_months`
