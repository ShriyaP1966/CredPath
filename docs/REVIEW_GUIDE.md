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

## `src/credpath/api/` (Member 4's code; not written or edited by M1)

This is M4's code. M1 has not reviewed it and the lines below only say what the modules contain, from
reading their routes and imports. It does not yet include `/v1/decisions` or `/v1/recourse`; recourse
is not wired into the API. If you review it, `docs/api-integration.md` is the contract it must meet.

### `main.py` (77 lines)
**Does:** `create_app(settings)` builds the FastAPI app with `GET /healthz`, `GET /readyz` (503 when
the schema file cannot be read), `GET /version` and `GET /v1/schema` (returns the schema file, 503 if
unavailable); a module-level `app` is created from settings read from the environment.
**Be able to explain:** why `/readyz` depends on the schema file, and what is not there yet.

### `settings.py` (70 lines) and `run.py` (19 lines)
**Does:** `settings.py` defines `AppSettings` and loads the YAML configuration (strict key set: service name,
version, host, port, schema path); `load_settings_from_env` reads the config file's location from the
`CREDPATH_CONFIG` environment variable; `run.py` starts the app with `uvicorn` using the host and port
from those settings.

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
| `api/main.py` | TODO(lead) | TODO | TODO | M4's code |
| `api/run.py` | TODO(lead) | TODO | TODO | M4's code |
| `api/settings.py` | TODO(lead) | TODO | TODO | M4's code |
