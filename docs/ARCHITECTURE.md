# CredPath architecture (draft)

> DRAFT. Items marked **TODO** need a teammate's work or real numbers from
> Member 3's model bundle; nothing here is a measured result unless it says where it was measured.
> Status legend: **built** = in this repository and tested; **planned** = owned by another member and
> not yet delivered.

## 1. What the system does

CredPath sits next to a lender's own credit model. For each decision it (1) explains why, (2) gives a
rejected applicant feasible, plausible paths to approval, each with a **Recourse Warranty**
(*robustness under an assumed noise model*, never a guarantee), and (3) routes decisions with unstable
reasoning to a human (the Reliability Gate: **planned**, Member 3). It is a decision-support
prototype on public/synthetic data, not a certified product. Problem statement and rules:
`docs/COMMON_RULES.md`.

## 2. Big picture

```mermaid
flowchart TB
  UI["Applicant report + Lender console (React) - planned, M2"]
  API["API (FastAPI): auth, validation, rate limits, audit chain - planned, M4"]
  FAST["Fast path: validate, predict, explain (SHAP) - planned, M3/M4"]
  SVC["RecourseService - built, M1"]
  SEARCH["Recourse search + plausibility - built, M1"]
  WAR["Warranty: K-model ensemble + noise - built, M1"]
  BUNDLE["Model bundle: model, ensemble, calibration, background, manifest - planned, M3"]
  CFG["configs: policy.yaml, schemas, datasets - policy and sample built, rest planned"]
  CON["contracts/: models, JSON Schema, bundle format, API draft - built, M1"]

  UI -->|"typed client from OpenAPI"| API
  API --> FAST
  API -->|"POST /v1/recourse (worker thread, cached)"| SVC
  SVC --> SEARCH --> WAR
  FAST --> BUNDLE
  SEARCH -->|"Predictor interface only"| BUNDLE
  WAR -->|"Predictor interface only"| BUNDLE
  CFG --> API
  CFG --> SEARCH
  CON -.->|"shapes everything above"| API
```

If your viewer does not render Mermaid, read it as: UI -> API -> (fast path: model + SHAP) and
(slow path: `RecourseService` -> search -> warranty), both reading the verified bundle through the
`Predictor` interface only, configured by `configs/` and shaped by `contracts/`.

## 3. Components and owners

| Area | Path | Owner | Status |
|---|---|---|---|
| Contracts (Pydantic models, JSON Schema, bundle format, API draft, key list) | `contracts/`, `src/credpath/common/models.py`, `src/credpath/common/config.py` | M1 | built |
| Schema loader, typed schema, safe expressions, safe YAML | `src/credpath/common/` | M1 | built (only a **test-fixture** sample schema exists; real `configs/schemas/*.yaml` are M3's, TODO) |
| Recourse: candidates, beam search, plausibility, diversity and dominance | `src/credpath/recourse/` | M1 | built |
| Recourse Warranty and the warranty-aware search | `src/credpath/recourse/warranty.py`, `src/credpath/recourse/robust.py` | M1 | built, tested on a synthetic model only |
| Service layer for the API (cache, rounding, errors) | `src/credpath/recourse/service.py` | M1 | built, not yet wired to a real API |
| Evaluation and baselines (naive, DiCE) | `src/credpath/recourse/evaluation.py`, `src/credpath/recourse/baselines.py` | M1 with M3 | machinery built; real runs need the bundle |
| Data, training, ensembles, calibration, bundle build and verification | `src/credpath/ml/` | M3 | **planned (TODO)** |
| Explanations (SHAP, LIME), agreement, reliability, fairness | `src/credpath/xai/` | M3 | **planned (TODO)** |
| API, auth, audit chain, rate limits, CI | `src/credpath/api/`, `.github/` | M4 | **planned (TODO)**; `.github/` holds only the PR template and a commented `CODEOWNERS`, there is no CI workflow yet |
| Web app, locales, accessibility | `apps/web/` | M2 | **planned (TODO)** |

## 4. The two request paths

**Fast path (`POST /v1/decisions`).** Validate (model built from the schema) -> derive features ->
predict through `Predictor` -> approve if `risk <= approval_threshold` -> respond with a `Decision`
(+ explanation). If a recourse result for the same input, bundle and config is already cached it is
attached; the fast path never waits for a search.

**Slow path (`POST /v1/recourse`).** `RecourseService.recourse(applicant)` in a worker thread:

1. Score the applicant; refuse if already approved.
2. Generate candidate moves per actionable feature from the schema (direction, bounds, step multiples,
   allowed category transitions, observed range). Immutable, protected, id, excluded and derived
   features are never candidates.
3. Beam search over combinations up to `max_changes`, one vectorised model call per layer; derived
   features recomputed after each change; success is `risk <= approval_threshold - margin`.
4. Drop unrealistic states (observed range and kNN radius against the bundle's background rows).
5. Repeat with each feature of the best path forbidden to find different feature sets.
6. Score every candidate's warranty (K ensemble members + N noisy copies), drop dominated paths,
   keep those at or above `warranty.min_warranty`; if none, widen the search margin and repeat up to
   `recourse.margin_max`; otherwise return the best as `low_warranty` or report `no_feasible_path`.
7. Round scores and costs per `api_guard.output_decimals` (never the feature values), stamp provenance,
   cache by input hash + bundle hash + config hash.

Everything the engine needs from a model is `Predictor.predict_proba` (calibrated probability of the
adverse label, lower is better); `contributions` is optional and recourse never calls it.

## 5. Configuration layers (no hardcoding)

| What | Where |
|---|---|
| Thresholds, margins, sizes, seeds, budgets, rounding | `configs/policy.yaml` (typed by `common/config.py`, keys in `docs/policy-keys.md`) |
| Features, types, bounds, steps, mutability, direction, costs, lead times, noise, formulas | `configs/schemas/<dataset>.schema.yaml` (validated by `contracts/feature_schema.json`) |
| Dataset source, target, splits | `configs/datasets/<dataset>.yaml` (TODO, M3) |
| URLs, ports, secrets, cache size, body limit | environment / `configs/app.yaml` (TODO, M4) |
| Text in every language | `apps/web/src/locales/*.json` (TODO, M2); Python emits keys + numbers only (`contracts/emitted_keys.json`) |

## 6. Security boundaries

* **Formulas** from schema files are hostile input: ADR 0001. **Model files** are never unpickled:
  ADR 0002. **YAML** uses a safe loader (no Python tags, no duplicate keys, optional size cap).
* **Requests** (design, shown working in the reference endpoint in `docs/golden-examples/backend/`;
  the real API is Member 4's, **TODO(M4)**): validated by a model built from the schema
  (`extra="forbid"`, strict types, bounds), with a streaming body-size limit; error bodies carry keys
  only, never applicant values.
* **Logs** hold hashes, never applicant records. **Outputs** are rounded (extraction guard); per-key
  and per-IP rate limits are the API's job (TODO, M4).
* **Honesty guards:** every benchmark output carries a data label; the warranty is worded per
  ADR 0003.

## 7. Testing strategy

Unit tests for every public function; property tests (hypothesis) for the recourse guarantees
(immutable fields untouched, bounds and direction respected, derived values consistent, paths really
flip the decision, determinism, warranty in [0, 1]); hand-run mutation checks (deliberately break the
maths and confirm tests fail; not automated); contract tests
against the JSON Schema; golden examples with their own tests. Slow statistical suites are marked
`slow` (`make test-fast` skips them). Every manual check is run by a person and logged in
`docs/manual-test-log.md`. **All behavioural evidence so far comes from a synthetic model**; a bug in
that test model once made scores meaningless, which is why real-bundle runs are a separate gate.

## 8. Performance budgets

| Item | Target (rules, section 9) | Measured |
|---|---|---|
| Fast path p95 | < 300 ms | TODO(M3/M4): needs the real model and API |
| Full verified recourse p95 | < 8 s | synthetic test model: about 1 to 2 s (dev benchmark `make bench-latency` and an earlier ad-hoc script; varies by machine and run); TODO(M3): repeat on the real bundle |
| API memory | < 450 MB | TODO(M4): not measured |
| Plausibility build | once per bundle | about 0.3 to 0.5 s for 3,000 synthetic background rows (two measurements); TODO(M3): choose the real background size |

## 9. Deployment modes (from the team plan; none built)

Mode A: laptop + Cloudflare Quick Tunnel for the live demo. Mode B: Vercel + Render free tier.
Mode C: recorded real output with a visible badge. **TODO(M4):** runbook and tunnel/standby rehearsal.

## 10. Decisions

See `docs/adr/` (safe expressions, no pickle, warranty definition, derived features, dominance
filter) and `docs/decisions-log.md`.
