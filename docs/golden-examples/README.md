# Golden examples

One small, fully working, fully tested example per area. When you (or your coding agent) write
new code, say: **"follow the pattern in this file."** Each example is a pattern to copy, not code
to import.

| For | Example | Run its tests |
|---|---|---|
| M4, backend | `backend/endpoint.py` + `test_endpoint.py`: `POST /v1/decisions`, request validation built from the schema, body-size limit, keyed errors, provenance, rounded output, OpenAPI. Plus `POST /v1/recourse` (`test_recourse_endpoint.py`): worker thread, cache, 409 for approved applicants, decisions attach cached recourse | `python -m pytest docs/golden-examples/backend` |
| M3, ML/XAI | `ml_xai/occlusion.py` + `test_occlusion.py`: seeded, vectorised, schema-driven attribution through the `Predictor` interface | `python -m pytest docs/golden-examples/ml_xai` |
| M2, web | `web/src/SchemaField.tsx` + `SchemaField.test.tsx`: one accessible form field built from a schema feature, labels and errors from locale keys | `cd docs/golden-examples/web && npm ci && npm test && npm run typecheck` |

If you received these as `credpath-golden-examples.zip`, unzip it at the repository root (the
tests read `configs/policy.yaml` and `tests/fixtures/sample.schema.yaml` relative to it, and import
`credpath.common`, so you also need `credpath-contracts-v0.1.zip` unpacked there).

Python needs the dev install: `pip install -e ".[dev]"` (adds FastAPI and httpx for the backend
example). The web example needs Node.js LTS; `npm ci` uses the pinned `package-lock.json`.

## What every example shows

1. **No hardcoding.** Thresholds, sizes, seeds, bounds, feature names, labels and options come
   from `configs/policy.yaml`, the schema YAML, or locale files, and are passed in as arguments or
   props. The tests include a *swap test*: change the schema or policy and behaviour changes with
   no code edit.
2. **Keys and numbers, not sentences.** Python emits `{key, params}`; text lives in
   `apps/web/src/locales/*.json`.
3. **Contracts first.** Inputs and outputs are `credpath.common.models` types (`Predictor`,
   `Decision`, `Attribution`, ...).
4. **Safe by default.** Strict validation with `extra="forbid"`, size limits, no raw applicant data
   in logs or error bodies, no `eval`, no pickle.
5. **Tests beside the code**: happy path, every error branch, determinism, and at least one
   property or swap test.

## Notes and known gaps

* The ML/XAI example is a teaching method, not SHAP. Its `n_samples` and `seed` are read from
  policy keys in the test (`xai.lime_num_samples`, `xai.lime_seeds`); if you adopt it for real,
  add dedicated keys (additive contract change: `policy-keys.md` + `CHANGELOG.md`).
* The web example's option-label convention (`<label_key minus ".label">.option.<category>`),
  the `form.field.*` keys and the `error.*` keys are proposals for M2 to confirm in `en.json`.
  `schema-types.ts` is a stand-in: generate real API types from `contracts/openapi.json`.
* Locale files here (`web/src/locales/en.json`) are test fixtures for the example, not the app's
  locale file (owner: M2).
