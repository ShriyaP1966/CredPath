# Review guide (for the lead's own line-by-line review)

Almost all of this code was written by an AI assistant under your direction. The team rule is "a human reviews all AI-generated code before merge"; this
guide is a map for doing that review properly. It tells you, module by module, what the code does,
which tests cover it, what you should be able to **explain to a judge without looking**, and where
to push hardest. The module list is checked by a test (`tests/unit/test_review_guide.py`): every
file under `src/credpath/` must appear here.

## How to review a module (about 20 minutes each, in the order below)

1. Read the module top to bottom. Read the docstring first; it states what the module promises.
2. Open the tests listed for it. For one important behaviour, **break the code on purpose** (flip a
   comparison, remove a check), run that module's tests, confirm they fail, then undo. Tests that
   cannot fail are worth nothing. (The mutation checks run so far, and the ones still to try, are
   recorded in `docs/MUTATION_CHECKS.md`.)
3. Search the module for literals: any number, threshold, feature name or sentence typed in code is a
   bug under the no-hardcoding rule (`tests/unit/test_no_feature_names_in_code.py` catches feature
   names only).
4. Answer the "be able to explain" questions aloud. If you cannot, ask for an explanation or change
   the code until you can.
5. Record the result in the review log at the end (module, date, notes, open questions).

Run all tests for one module quickly with `python -m pytest <test file> -q`. The full suite is
`python -m pytest` (several minutes); `-m "not slow"` skips the slow suites.

## Suggested order

`common/` first (everything depends on it), then `recourse/` from the inside out:
candidates, plausibility, core, search, warranty, robust, output, service, then evaluation and
baselines, benchmark and the demo tools last.

---

## `src/credpath/common/`

### `errors.py` (47 lines)
**Does:** the typed exceptions (`CredPathError` and children). **Tests:** used throughout; see
`test_schema_loader.py`, `test_safe_expr.py`, `test_service.py`.
**Explain:** why errors are typed (callers map them to HTTP statuses and keyed messages; no string
matching). **Watch:** that no code swallows exceptions silently (search for `except` and read each).

### `hashing.py` (41 lines)
**Does:** canonical JSON (sorted keys, no spaces, no NaN) and SHA-256. Used for input hashes, cache
keys, the config hash and the future audit chain. **Tests:** `test_hashing.py`.
**Explain:** why two equal structures must give identical bytes. **Watch:** floats in canonical
JSON; `allow_nan=False` makes NaN an error rather than a silent difference.

### `yaml_io.py` (77 lines)
**Does:** safe YAML reading: no Python tags, duplicate keys refused, optional size cap.
**Tests:** `test_schema_loader.py` (a `!!python/object` tag, duplicate keys, oversize).
**Explain:** why plain `yaml.load` is dangerous (arbitrary code) and why duplicate keys matter (a
second `mutability:` could silently override the first). **Watch:** the `S506`/`B506` suppression
comment; confirm the loader really subclasses `SafeLoader`.

### `models.py` (484 lines): the contracts
**Does:** every shared data shape (`Decision`, `Explanation`, `RecoursePath`, `Warranty`,
`RecourseResult`, `AuditRecord`, `BundleManifest`, `KeyedMessage`, `Provenance`) and the `Predictor`
interface plus `checked_predict_proba`. **Tests:** `test_models.py` plus most other tests.
**Explain:** `Predictor.predict_proba` returns calibrated probability of the *adverse* label, lower
is safer; why models forbid unknown fields and are immutable; the `Warranty` invariants
(`value == min(...)`, interval contains value); why messages are keys and numbers, never prose.
**Watch:** the contract is frozen at G0, so any change needs consumer sign-off and a changelog entry.

### `config.py` (158 lines): the policy shape
**Does:** typed `PolicyConfig` with no defaults, `load_policy`, `policy_hash`. **Tests:**
`test_policy.py`. **Explain:** why there are no defaults in code (every value is visible in
`configs/policy.yaml`; swap tests), and the cross-checks (`margin_max < approval_threshold`).
**Watch:** relations the policy cannot check (for example `xai.top_k` against the number of
features) are left to other code; make sure they are, in fact, checked there.

### `schema_models.py` (281 lines) and `schema_loader.py` (166 lines)
**Do:** typed feature schema, the cross-feature checks JSON Schema cannot express, and the
loading pipeline (safe YAML, then JSON Schema, then typed objects, all problems reported together).
**Tests:** `test_schema_loader.py`, `test_feature_schema.py`.
**Explain:** the views (`input_features`, `actionable_features`, `derived_features`,
`protected_features`), why derived features are immutable (ADR 0004), how `compute_derived` orders
dependent derived features. **Watch:** pydantic runs `model_post_init` before the "after" validator
(a bug found here once); check that an invalid schema reports every problem.

### `safe_expr.py` (217 lines): the formula sandbox
**Does:** compiles a formula after an AST allow-list, then evaluates it with `simpleeval`;
vectorised with a row-by-row fallback. **Tests:** `test_safe_expr.py` (41 hostile or invalid formulas, the
"nothing ran" test), property test for vector versus row-wise equality.
**Explain:** the two layers and why both exist (ADR 0001); what the allow-list contains; why results
must be finite. **Watch:** this is the security-critical file. Try your own hostile formulas.

---

## `src/credpath/recourse/`

### `keys.py` (84 lines) and `emitted_keys.py` (57 lines)
**Do:** the registry of every message key the package can emit (with exact parameter names) and the
generator for `contracts/emitted_keys.json`. **Tests:** `test_recourse_output.py` (registry, file in
sync, no unregistered key literal in the source). **Explain:** the "keys and numbers only" rule and
why `from`/`to` are never rounded. **Watch:** adding an emission without registering it.

### `candidates.py` (219 lines)
**Does:** for each actionable feature, the allowed single moves (direction, bounds, step multiples,
category transitions, observed range). **Tests:** `test_candidates.py`.
**Explain:** how `max_step_multiples` limits a move, how binary and ordinal features move, why a
feature with no allowed move produces no candidates. **Watch:** float noise cleanup (`_clean`), the
bound-snapping tolerance, and the cost normalisation (`cost_weight * |change| / range`).

### `plausibility.py` (158 lines)
**Does:** rejects candidates outside the observed range or too far from real applicants (kNN radius
at a policy percentile, leave-one-out). **Tests:** `test_plausibility.py`.
**Explain:** the encoding (numeric by bounds, ordinal by rank, one-hot categorical), why it is
built once per bundle (O(n²)). **Watch:** the squared-distance trick and its tolerance.

### `core.py` (454 lines): the search internals
**Does:** states, batch scoring, the beam search for one margin, dominance filter, diversified
search (re-search with each feature of the best path forbidden), fallback selection, result
builders. **Tests:** `test_dominance.py`, `test_search.py`, `test_search_properties.py`.
**Explain:** beam search layer by layer; why states that already succeed are not expanded; one batch
per layer; deterministic tie-breaking; the dominance rule and why a higher-warranty superset is kept.
**Watch (important):** a gain of one ensemble member can keep a "plus one step" path whose interval
overlaps the original (a policy question for you). `core.py` has no test file named after it; it is
covered through the search and dominance tests.

### `search.py` (118 lines)
**Does:** `find_paths`, the plain search (no warranty); also the naive baseline at margin 0.
**Tests:** `test_search.py`, `test_search_properties.py` (immutable fields, bounds, direction,
derived consistency by an independent route, the decision really flips, determinism).
**Explain:** what "success" means (`risk <= threshold - margin`), cost and lead time of a path.

### `warranty.py` (188 lines)
**Does:** the Wilson interval, the noise model, model-shift and noise validity.
**Tests:** `test_warranty.py` (known Wilson values, exact relative-noise definition, independent
recount of model shift, clipping, spread, determinism). **Explain:** every line of
`docs/warranty.md`; why relative sigma is a fraction of the *value*; why draws are seeded from a hash
of the modified applicant. **Watch:** two hand-run mutations were caught (range-based sigma,
reversed comparison; see `docs/MUTATION_CHECKS.md`); try others.

### `robust.py` (223 lines)
**Does:** `find_robust_paths`: widen the search margin until a path reaches `min_warranty`, **always
measuring the warranty at the base bar**; three statuses; cache key. **Tests:** `test_robust.py`,
`test_warranty_properties.py`. **Explain:** why the bar must not move (a path on its bar is approved
by about half of any retrained models; ADR 0003); what `low_warranty` returns. **Watch:** this is
where a design flaw was found late; re-derive the reasoning yourself.

### `output.py` (97 lines)
**Does:** rounds scores and costs for display (`round_result`), never feature values.
**Tests:** `test_recourse_output.py`. **Explain:** why `from`/`to` stay exact (a person applying a
path by hand must reproduce the decision).

### `service.py` (298 lines)
**Does:** `RecourseService` (cache, rounding, plausibility built once), `RecourseAssets.from_bundle`
against a Protocol of Member 3's bundle. **Tests:** `test_service.py`, `test_bundle_adapter.py`,
the golden endpoint tests. **Explain:** thread safety, what is cached, what is never cached (errors),
why the module must not import `credpath.ml` (enforced by a test).

### `evaluation.py` (443 lines), `baselines.py` (294 lines), `benchmark.py` (280 lines)
**Do:** the benchmark machinery: one yardstick for every method, CredPath/naive/DiCE wrappers, one
entry point and report rendering. **Tests:** `test_evaluation.py`, `test_baselines.py`,
`test_benchmark.py`. **Explain:** why validity is measured against a *separate* evaluation ensemble;
why DiCE is given each applicant's own permitted values (the first version was unfairly strong);
why every output is labelled. **Watch:** that no text claims superiority; that the data label can
never be omitted.

### `demo.py` (82 lines)
**Does:** the demo command and result printer; stops with a clear message until Member 3's loader
exists. **Tests:** `test_demo.py`.

---

## `src/credpath/ml/` (Member 3's; delivered, not written or edited by M1)

M1 only read `bundle.py` and `verify_bundle.py` in full (they are what recourse depends on); for the
others the lines below are the module's own one-line description, not a review. If you review them,
the open items M1 knows about are: some `mypy` and `ruff` errors, and `train.py` imports
`credpath.xai.explain` and `credpath.xai.reliability`, which do not exist yet.

### `bundle.py` (349 lines) and `verify_bundle.py` (38 lines)
**Does:** `verify_bundle` checks every file of a bundle against the SHA-256 values in
`manifest.json` before anything is parsed (refuses pickle-type files, unlisted or missing files, and
paths that escape the folder); `load_bundle` then loads the schema, policy, background rows, the
main model and the warranty, stability and evaluation ensembles into a `VerifiedBundle`.
**Be able to explain:** why verification happens before loading, and which attributes recourse reads
(six; see `docs/api-integration.md`).

### `calibrate.py` (138 lines), `ensemble.py` (296 lines), `data.py` (479 lines), `train.py` (392 lines)
**Does (module descriptions only):** calibration fitted on validation data and saved as plain JSON
(never pickle); LightGBM training, bootstrap warranty ensembles and the `Predictor` wrapper;
dataset loading, caching and deterministic stratified splitting; the training pipeline that writes a
bundle. **Not reviewed by M1.**

## `src/credpath/xai/` (Member 3's code; not written or edited by M1)

This is M3's code, written with AI assistance and **not yet human-skimmed**. M1 has not reviewed it
or run it; the lines below only say what each file contains, from reading it. The package has an
`__init__.py` (24 lines) that is not listed separately. Hard-coded values noticed while reading are
named under "Watch" because the no-hardcoding rule applies to M3's code as well; they are not
judgements on whether each one is acceptable.

### `keys.py` (46 lines) and `emitted_keys.py` (58 lines)
**Do:** `keys.py` registers the three reason keys the Reliability Gate can emit
(`explanation.reason.low_seed_stability`, `low_method_agreement`, `low_ensemble_stability`), each with
the parameters `score` and `min_score`. `emitted_keys.py` renders that registry as
`contracts/emitted_keys_xai.json`; with `--check` it exits 1 if the file is out of date.
**Be able to explain:** the same "keys and numbers only" rule as `recourse/keys.py`, and which file
Member 2's locale check should read.

### `shap_explain.py` (166 lines)
**Does:** per-row attributions as contract `Attribution` objects sorted by absolute value (name
tie-break). `shap_attributions` uses the model's own `contributions` (raises if the model has none);
`occlusion_attributions` replaces each feature with background values, scores the copies through
`predict_proba` only, and reports risk minus the mean replaced risk; its draws are seeded from
`(seed, feature, row)`. Also defines `ExplanationInputError`, `sorted_attributions` and `row_key`.
**Be able to explain:** native contributions are in log-odds and occlusion values are in probability
points, so they are compared by rank, never added.

### `lime_explain.py` (139 lines)
**Does:** `local_surrogate_weights`, a LIME-style surrogate written directly instead of using
`lime.lime_tabular`: random on/off masks over the features, absent numeric features take the
background mean, absent categorical features take a real background value, one batched
`predict_proba` call, then a weighted ridge regression whose coefficients are the attributions.
Raises `SurrogateError` if `num_samples` is below the number of features.
**Be able to explain:** why the library was not used (the file's own docstring gives the reason).
**Watch:** three constants are typed in the file (kernel scale 0.75, ridge alpha 1.0, presence
probability 0.5); each has a comment saying it is the published default, not policy.

### `reliability.py` (311 lines)
**Does:** the Reliability Gate. Signals: margin, seed stability (mean pairwise top-k overlap between
surrogate runs), method agreement (native attributions versus the mean surrogate), ensemble
disagreement and ensemble stability. `assess_reliability` scores with a logistic-regression
meta-model when one is supplied (score = 1 minus predicted error risk; stable if the risk is at or
below the fitted cutoff), otherwise the minimum of the three overlap signals against `min_score`.
`fit_reliability_meta` fits the meta-model on validation signals and picks the cutoff that matches
`review_budget`; the model is stored as plain JSON (`ReliabilityMetaModel.to_dict`/`from_dict`, no
pickle). Unstable results carry keyed reasons.
**Be able to explain:** what "stable" means in each of the two scoring modes. **Watch:** typed
numbers: a fallback coefficient vector `(-1.0, -0.5, -0.5, 0.5, -0.5)` used when the validation data
has a single class, `max_iter=1000`, a standard-deviation floor of `1e-6`, a clip at 60.0 in the
logistic function, and the number 5 in an error message.

### `explain.py` (160 lines)
**Does:** `explain_applicant`, the entry point that returns one contract `Explanation` for one row:
native attributions (or occlusion when the model has no contributions), one surrogate per entry of
`policy.xai.lime_seeds`, the explanation-stability ensemble, then reliability. Raises
`ExplanationInputError` unless the input has exactly one row and every model feature. The
fallback `min_score` is `1 - policy.reliability.review_budget`, clamped to [0, 1].
**Be able to explain:** which policy keys it reads (`xai.top_k`, `xai.lime_num_samples`,
`xai.lime_seeds`, `reliability.review_budget`, `decision.approval_threshold`) and what the API
(M4) must pass in. **Watch:** the model's stability ensemble is used only for members that support
contributions; the disagreement count uses all members.

### `evaluate.py` (139 lines)
**Does:** a command-line tool: explains the first `--limit` rejected rows of a split (default 100)
and writes `reports/xai_metrics.json` (reliability score summary, unstable share, agreement, reason
counts, top-feature counts, latency). It reads thresholds and budgets from the bundle's own policy.
**Watch:** the string `"per_model"` is typed into the output; `--limit` has a default of 100;
nothing here has been run by M1.

### `fairness.py` (222 lines)
**Does:** `compute_fairness_audit`: for every protected feature in the schema, per group: size,
approval rate and true-positive approval rate with Wilson intervals, a small-sample warning, and
`find_robust_paths` on a capped, seeded sample of rejected rows to get a feasible-recourse rate and
median effort. Across groups with enough rows it reports a disparate-impact ratio (lowest over
highest approval rate) and gaps for equal opportunity, feasible-recourse rate and effort.
**Be able to explain:** that the groups come from the schema, not from code; that this measures
disparities and does not remove them. **Watch:** typed numbers: minimum reliable group size 30, 3
bins for a numeric protected feature, default cap of 15 audited rejected rows per group, default
seed 20261212.

### `benchmarks.py` (715 lines)
**Does:** the evaluation suite and `run_full_evaluation`, which loads a bundle and a test split,
runs five checks and writes `metrics.json`, per-check JSON files and `report.md`. **E1:** validity
of CredPath's best warranty path versus a naive path (margin set to 0) measured on the bundle's
evaluation ensemble; raises `BenchmarkError` if that ensemble is empty. **E2:** error rate of the
automatic decisions at the review budget, confidence-only versus confidence plus explanation
signals, with Wilson intervals. **E3:** deletion test: change in risk when the top-k attributed
features are set to a fill value versus k random features. **E4:** p50/p95 latency of the fast path
(predict plus explain) and slow path (robust recourse), and peak memory. **E5:** calls
`compute_fairness_audit`.
**Be able to explain:** why E1 needs a separate evaluation ensemble (see `docs/warranty.md`).
**Watch:** `plausibility_rate` in E1 is set to 1.0 whenever any path was found, not measured;
default sample sizes (40, 120, 80, 30, 15, 15), seed 20261212, 500 bootstrap resamples and the
coverage levels (0.50 to 1.00) are typed in the file; the E2 fallback blend is 0.5 of the margin
rank plus 0.5 of the reliability rank; `ctypes` calls for Windows memory use. Nothing here has been
run by M1, and no number from it should be quoted until `make report` produces it.

## `src/credpath/api/` (Member 4's code; not written or edited by M1)

This is M4's code. M1 has not reviewed it and the lines below only say what the modules contain, from
reading their routes and imports. It now includes `/v1/decisions` and `/v1/recourse` (PR B); the
contract they must meet is `docs/api-integration.md`.

### `main.py`
**Does:** `create_app(settings)` builds the FastAPI app. At startup it loads the verified model bundle
(`load_bundle`) once and builds the `RecourseService`; a load or verification failure is reported by
`/readyz` rather than crashing. Routes: `GET /healthz`, `GET /readyz` (503 `service.not_ready` when the
bundle is unavailable, and reports when no API key is configured), `GET /version`, `GET /v1/schema`
(the bundle's `schema.yaml`, 503 `schema.not_available` if unavailable), `GET /v1/audit/verify`,
`POST /v1/decisions` (fast path: scores via the `Predictor`, attaches recourse only when already
cached) and `POST /v1/recourse` (runs the CPU-bound search in a worker thread). Request bodies are
validated against the bundle's schema at runtime (`extra="forbid"`, bounds from the schema) with a
body-size limit; errors are keyed `{key, params}` and never echo applicant values. CORS origins, the
API key and the bundle path come from configuration or environment variables.
**Be able to explain:** why the bundle loads once at startup, why `/v1/decisions` never waits for a
search, and why errors carry keys and not prose.

### `settings.py` and `run.py`
**Does:** `settings.py` defines `AppSettings` and loads the YAML configuration (strict key set: service
name, version, host, port, bundle directory, body limit, cache size); `load_settings_from_env` reads the
config file's location from the `CREDPATH_CONFIG` environment variable, and host, port, CORS origins,
the API key and the bundle directory can each be overridden by an environment variable. `run.py` starts
the app with `uvicorn` using the host and port from those settings.

### `audit.py`
**Does:** an append-only in-memory hash chain for the audit trail. Each entry stores the hash of the
previous entry, so removing, reordering or altering any entry breaks the chain and `verify()` reports
the first broken index. Entries carry decision metadata and an input hash only — never raw applicant
values. The chain is intentionally not persisted: the free deploy host has an ephemeral filesystem, and
durable storage is a later concern.
**Be able to explain:** what the chain detects and what it does not (it detects tampering, it does not
prevent a privileged rewrite of the whole chain).

## Outside `src/` (read these too)

| Area | Where | Review focus |
|---|---|---|
| Policy values | `configs/policy.yaml`, `docs/policy-keys.md` | every value is a *starting* value to tune on validation data, never on test |
| Contracts | `contracts/` | changelog tells the story of every change since v0.1 |
| Reference endpoint | `docs/golden-examples/backend/` | what M4 will copy: errors keyed, no values in logs |
| Test support | `tests/support/` | the synthetic world. A bug here once made the model score 0.99 for a 0.09 risk. Never quote its numbers |
| Contract checks | `tests/contract/` | the executable promises Member 4 can run |

## Things you should be able to say about the whole system

* What the warranty is and is not, in one breath, in the approved wording.
* Which evidence is synthetic (all of it) and which is real (none yet).
* Three weaknesses without being asked: synthetic-only evidence; assumed noise model and proxy
  ensemble; modest diversity when one feature dominates.

## Review log (fill in as you go; `TODO` until you do)

| Module | Reviewed by | Date | Result | Open questions |
|---|---|---|---|---|
| `common/errors.py` | TODO(lead) | TODO | TODO | |
| `common/hashing.py` | TODO(lead) | TODO | TODO | |
| `common/yaml_io.py` | TODO(lead) | TODO | TODO | |
| `common/models.py` | TODO(lead) | TODO | TODO | |
| `common/config.py` | TODO(lead) | TODO | TODO | |
| `common/schema_models.py` | TODO(lead) | TODO | TODO | |
| `common/schema_loader.py` | TODO(lead) | TODO | TODO | |
| `common/safe_expr.py` | TODO(lead) | TODO | TODO | |
| `recourse/keys.py` | TODO(lead) | TODO | TODO | |
| `recourse/emitted_keys.py` | TODO(lead) | TODO | TODO | |
| `recourse/candidates.py` | TODO(lead) | TODO | TODO | |
| `recourse/plausibility.py` | TODO(lead) | TODO | TODO | |
| `recourse/core.py` | TODO(lead) | TODO | TODO | |
| `recourse/search.py` | TODO(lead) | TODO | TODO | |
| `recourse/warranty.py` | TODO(lead) | TODO | TODO | |
| `recourse/robust.py` | TODO(lead) | TODO | TODO | |
| `recourse/output.py` | TODO(lead) | TODO | TODO | |
| `recourse/service.py` | TODO(lead) | TODO | TODO | |
| `recourse/evaluation.py` | TODO(lead) | TODO | TODO | |
| `recourse/baselines.py` | TODO(lead) | TODO | TODO | |
| `recourse/benchmark.py` | TODO(lead) | TODO | TODO | |
| `recourse/demo.py` | TODO(lead) | TODO | TODO | |
| `ml/bundle.py` | TODO(lead) | TODO | TODO | |
| `ml/calibrate.py` | TODO(lead) | TODO | TODO | |
| `ml/data.py` | TODO(lead) | TODO | TODO | |
| `ml/ensemble.py` | TODO(lead) | TODO | TODO | |
| `ml/train.py` | TODO(lead) | TODO | TODO | |
| `ml/verify_bundle.py` | TODO(lead) | TODO | TODO | |
| `xai/keys.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/emitted_keys.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/shap_explain.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/lime_explain.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/reliability.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/explain.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/evaluate.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/fairness.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `xai/benchmarks.py` | TODO(lead) | TODO | TODO | M3's code; AI-assisted, not yet human-skimmed |
| `api/main.py` | TODO(lead) | TODO | TODO | M4's code |
| `api/run.py` | TODO(lead) | TODO | TODO | M4's code |
| `api/settings.py` | TODO(lead) | TODO | TODO | M4's code |
| `api/audit.py` | TODO(lead) | TODO | TODO | M4's code |
