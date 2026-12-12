# API integration: recourse in `/v1/decisions` and `/v1/recourse` (task T3)

For the pairing session between Member 1 (recourse) and Member 4 (API). Member 3's bundle loader
(handoff H2) plugs in at one point, marked below. A running reference for everything on this page
is `docs/golden-examples/backend/endpoint.py` (+ `test_recourse_endpoint.py`).

## Who owns what

| | Owner | Where |
|---|---|---|
| Search, warranty, rounding, cache key, `RecourseService`, `RecourseAssets` | M1 | `src/credpath/recourse/` |
| Routes, auth, rate limits, error bodies, config, SSE, audit chain | M4 | `src/credpath/api/` |
| Model bundle, verified loader, warranty ensemble, background sample | M3 | `src/credpath/ml/`, `artifacts/` |
| Locale text for every key | M2 | `apps/web/src/locales/*.json` |

## Start-up (once, from a verified bundle)

```python
# <-- M3's loader plugs in here: RecourseAssets.from_bundle(load_bundle(dir)) (next section), or
#     build the dataclass directly as below. See docs/bundle-format.md.
assets = RecourseAssets(
    schema=schema,
    policy=policy,
    predictor=bundle_main,  # a credpath.common.models.Predictor
    ensemble=bundle_warranty_members,  # K Predictors, calibrated on the main model's scale
    background=bundle_background,  # real rows (DataFrame)
    provenance=Provenance(
        model_version=..., bundle_hash=..., config_hash=policy_hash(policy), created_at=...
    ),
)
service = RecourseService(
    assets, InMemoryRecourseCache(max_entries=settings.recourse_cache_entries)
)
app = create_app(..., recourse_service=service)  # as in the golden example
```

* `RecourseService(...)` builds the plausibility model **once**. That costs O(n_background^2):
  about 0.5 s for 3,000 rows (measured on the test model), so ask M3 for a *bounded* background
  sample, not the full training set.
* `recourse_cache_entries` and the body-size limit are M4's configuration (`configs/app.yaml` /
  environment). Nothing numeric lives in `recourse/`.

## Building the assets from Member 3's bundle (`RecourseAssets.from_bundle`)

M3's loader is `credpath.ml.bundle.load_bundle(bundle_dir) -> VerifiedBundle`. M3 confirmed on
2026-12-11 that it exposes the six attributes below (names checked by tests). All models are `Predictor` objects whose `predict_proba` returns **calibrated risk in
[0, 1], lower is safer**, on the main model's scale; calibration is applied inside each `predict_proba`, there is no separate
calibration attribute:

| Attribute | Type | Used for |
|---|---|---|
| `main_model` | `Predictor` | decides approval; noise component of the warranty |
| `warranty_ensemble` | sequence of `Predictor` | model-shift component of the warranty (K members; **not** the evaluation ensemble) |
| `background` | `pandas.DataFrame` | real rows for the plausibility check (bounded size, see above); M3 supplies 1000 rows in `schema.model_features` order, derived columns included (we recompute them; a test covers this layout) |
| `schema` | `FeatureSchema` | features, bounds, noise, formulas |
| `policy` | `PolicyConfig` | thresholds, margins, seeds, rounding |
| `provenance` | `Provenance` | model version, bundle hash, config hash stamped on every result |

The bundle also carries `stability_ensemble` (5 models, for XAI stability only), `manifest`,
`bundle_hash` and `reliability_meta`. **Recourse never reads them.** They are not in the protocol, a
test gives the adapter a bundle whose extras raise on access and runs a full recourse call, and a
static test fails if any recourse module names `stability_ensemble`, `manifest` or
`reliability_meta`. (The cache key uses `provenance.bundle_hash`, the Provenance field, which is
not the loader's attribute.)

On our side this is `credpath.recourse.service.VerifiedBundleLike`, a `typing.Protocol` with exactly
those read-only attributes. **Nothing in `recourse/` imports `credpath.ml`** (a test enforces it), so
the adapter works before that package exists and unchanged after it lands:

```python
from credpath.ml.bundle import load_bundle  # M4 / the API layer imports this
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService

bundle = load_bundle(bundle_dir)  # M3: verifies SHA-256 before loading
assets = RecourseAssets.from_bundle(bundle)  # M1: checks the shape, maps the fields
service = RecourseService(
    assets, InMemoryRecourseCache(max_entries=settings.recourse_cache_entries)
)
```

`from_bundle` raises `RecourseInputError` with a clear message when an attribute is missing, a model
is not a `Predictor`, the warranty ensemble is empty or the background has no rows. It cannot see
whether a model is truly calibrated: every call goes through `checked_predict_proba`, which rejects
outputs outside [0, 1] or of the wrong shape.

* Tested with a fake bundle (`tests/unit/test_bundle_adapter.py`), never with the real one.
* **TODO(M3):** confirm that `provenance.config_hash` is
  `credpath.common.config.policy_hash(policy)` (or tell us how it is computed). The cache key uses
  it, so it must change whenever the policy changes.
* **TODO(M3):** the real loader must give a warranty ensemble whose members return calibrated risk
  (see `docs/bundle-format.md`, "Warranty ensemble requirements").

## Request flow

```
UI --POST /v1/decisions--> API --Predictor--> decision (fast, < 300 ms budget)
                                   |  rejected? attach recourse ONLY IF already cached
                                   v
UI --POST /v1/recourse---> API --worker thread--> RecourseService.recourse()   (~0.4 s typical)
                                   |  cache key = input hash + bundle hash + config hash
                                   v
                           RecourseResult (rounded) --> UI shows paths, roadmap, warranty
```

1. `/v1/decisions` never waits for a search: `service.cached(values)` is a pure lookup.
2. `/v1/recourse` runs `service.recourse(values)` **in a worker thread** (`run_in_threadpool` or a
   plain `def` route). It is CPU-bound; never call it on the event loop.
3. For G1 the call is synchronous and fast enough. True progress reporting (SSE/async job, cached
   by the same key) is M4's slow-path work at B+16 to B+20; the service API does not change.
4. `RecourseService` and `InMemoryRecourseCache` are thread-safe. Two simultaneous identical
   requests may both compute; the answers are identical.

## What the service does for you (do not repeat it)

* Rounds scores and costs per `policy.api_guard.output_decimals` (`round_result`). It never rounds
  feature values (`from` / `to`), so a path applied by hand reproduces the decision. **Do not
  round again.**
* Stamps `Provenance` and `margin_used`; caches by `service.cache_key(applicant)`.
* `with_warranty=False` runs the plain search (no warranty), which is faster.

## `RecourseService` call surface

Everything the API layer calls, in one place (`credpath.recourse.service`):

| Call | Returns | Notes |
|---|---|---|
| `RecourseService(assets, cache)` | the service | Builds the plausibility model once. Raises `RecourseInputError` if the background rows cannot support it (fewer rows than `plausibility.knn_k`, missing columns). |
| `service.recourse(applicant, *, with_warranty=True)` | `RecourseResult` (rounded, cached) | The slow path. `with_warranty=False` runs the plain search (`warranty: null`), faster. Run it in a worker thread. |
| `service.cached(applicant, *, with_warranty=True)` | `RecourseResult` or `None` | A pure cache lookup. **Never computes**, so it is safe on the fast path. |
| `service.cache_key(applicant, *, with_warranty=True)` | `str` | Input hash + bundle hash + config hash (+ the warranty flag). |
| `service.provenance` | `Provenance` | Model version, bundle hash, config hash, as stamped on every result. |
| `RecourseAssets.from_bundle(bundle)` | `RecourseAssets` | See the previous section. |
| `InMemoryRecourseCache(max_entries)` | cache | Thread-safe LRU; `.hits`, `.misses`, `len(cache)`. Anything with `get(key)` / `put(key, value)` works (`RecourseCache`). |

**The applicant argument** is a mapping from the schema's *input* feature names to JSON-compatible
values (numbers, booleans, category strings) that the API has already validated. Extra keys are
ignored; derived and protected features are not needed. **Exceptions** are listed in the errors
table below; none are caught inside the service, and failed calls are never cached.

## Errors (typed exceptions, mapped to HTTP by the API)

| Exception from `service.recourse` | HTTP | Keyed error body (proposed, M4 owns the `error.*` registry) |
|---|---|---|
| `ApplicantNotRejectedError` | 409 | `error.applicant_not_rejected` |
| `FormulaEvaluationError` | 500 | `error.derived_feature_failed` |
| `PredictorOutputError` | 500 | `error.model_output_invalid` |
| `RecourseInputError` | 500 | `error.recourse_unavailable` (the API already validated input, so this is a server-side inconsistency) |

Log the input hash only, never applicant values. Body validation errors (400/413/422) are produced
before the service is called, exactly as in `/v1/decisions`.

## Request and response examples (SYNTHETIC)

> **SYNTHETIC.** These bodies come from the reference endpoint (`docs/golden-examples/backend/`) running
> an analytic test model, not a real model. The shapes are real; the numbers mean nothing. A test
> regenerates them from the code and compares, so they cannot drift
> (`python -m tests.support.api_examples --write` refreshes them).

The applicant (the request body of `POST /v1/decisions` and `POST /v1/recourse`):

<!-- example:request_applicant -->
```json
{
  "balance": 18000,
  "limit": 50000,
  "on_time_months": 12,
  "employment": "full_time",
  "education": "college",
  "has_guarantor": false
}
```

`POST /v1/decisions` for that applicant, before any recourse has been computed. The decision is
`rejected`; `recourse` is `null` because the fast path never waits for a search:

<!-- example:decisions_response_before_recourse -->
```json
{
  "decision": {
    "decision": "rejected",
    "risk": 0.36,
    "approval_threshold": 0.3,
    "input_hash": "4edd1940b1a6a394fc7185b17acee7c8c45481976d3e3eb83ad3724c883d5cd0",
    "provenance": {
      "model_version": "test-model",
      "bundle_hash": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
      "config_hash": "64c1a0c197a564d5206d9967c583cc4cd0c7008c8229b3a6e2ac726e8fdaee2b",
      "created_at": "2026-01-02T03:04:05Z"
    },
    "review_reason_keys": []
  },
  "explanation": null,
  "recourse": null
}
```

`POST /v1/recourse` for the same applicant (rounded to `policy.api_guard.output_decimals`; feature
values `from`/`to` are exact; every message is a `key` plus `params`, never prose). A second
`POST /v1/decisions` now returns this same object in its `recourse` field:

<!-- example:recourse_response -->
```json
{
  "status": "feasible",
  "paths": [
    {
      "steps": [
        {
          "feature": "balance",
          "from": 18000.0,
          "to": 12000.0,
          "lead_time_months": 0,
          "cost": 0.11,
          "message": {
            "key": "path.step.decrease",
            "params": {
              "feature": "balance",
              "from": 18000.0,
              "to": 12000.0,
              "months": 0
            }
          }
        }
      ],
      "cost": 0.11,
      "lead_time_months": 0,
      "predicted_risk": 0.24,
      "warranty": {
        "value": 1.0,
        "ci_low": 0.84,
        "ci_high": 1.0,
        "model_shift_validity": 1.0,
        "noise_validity": 1.0,
        "n_models": 20,
        "n_noise": 200
      },
      "roadmap": [
        {
          "months": 0,
          "step_indices": [
            0
          ],
          "message": {
            "key": "path.roadmap.milestone",
            "params": {
              "months": 0,
              "n_steps": 1
            }
          }
        }
      ]
    }
  ],
  "reason_keys": [
    {
      "key": "recourse.reason.target",
      "params": {
        "risk": 0.36,
        "target": 0.24,
        "margin": 0.06
      }
    },
    {
      "key": "recourse.reason.search_stats",
      "params": {
        "evaluated": 181,
        "implausible": 0,
        "over_cost_cap": 0,
        "dominated": 2
      }
    },
    {
      "key": "recourse.reason.margin_widened",
      "params": {
        "start_margin": 0.02,
        "margin": 0.06
      }
    }
  ],
  "margin_used": 0.06,
  "provenance": {
    "model_version": "test-model",
    "bundle_hash": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
    "config_hash": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
    "created_at": "2026-01-02T00:00:00Z"
  }
}
```

**Note on the two `provenance` blocks above.** They differ (`config_hash`, `created_at`) only because
of how the reference endpoint is wired: it stamps decisions with `policy_hash(policy)` and the
current clock, while recourse carries the provenance of the test fixture's assets (a placeholder
hash). In the real API both come from the same loaded bundle, so a decision and its recourse must
show the same `model_version`, `bundle_hash` and `config_hash`. The contract checks do not compare
them yet; see the TODO(M3) in the bundle section above on how `provenance.config_hash` is computed.

Errors always have the shape `{"errors": [{"key", "params"}]}`, with no applicant values inside.
An applicant who is already approved gets **409**:

<!-- example:error_409_already_approved -->
```json
{
  "errors": [
    {
      "key": "error.applicant_not_rejected",
      "params": {}
    }
  ]
}
```

A field out of bounds, missing, unknown or of the wrong type gets **422** (the first problem found):

<!-- example:error_422_invalid_field -->
```json
{
  "errors": [
    {
      "key": "error.invalid_input",
      "params": {
        "field": "balance",
        "reason": "greater_than_equal"
      }
    }
  ]
}
```

A body that is not JSON gets **400**:

<!-- example:error_400_invalid_json -->
```json
{
  "errors": [
    {
      "key": "error.invalid_json",
      "params": {}
    }
  ]
}
```

A body above the configured size limit gets **413** (the limit is configuration, not code):

<!-- example:error_413_body_too_large -->
```json
{
  "errors": [
    {
      "key": "error.body_too_large",
      "params": {
        "max_bytes": 2048
      }
    }
  ]
}
```

## Contract checks Member 4 can run against their API

`tests/contract/recourse_contract.py` is a stand-in contract test: point it at your API and it
checks the promises on this page and in `contracts/api-draft.md`, so we can pair against something
executable. `dist/credpath-m4-integration.zip` bundles this page, the whole `tests/contract/`
folder and the engine files the tests import, with a `README_FOR_M4.txt` (exact package versions,
how to run them, which single file to copy into your repo). It needs only an HTTP client with `.post(url, json=...|content=...)` and `.get(url)`
(FastAPI's `TestClient` works):

```python
from tests.contract.recourse_contract import assert_recourse_contract

assert_recourse_contract(
    client,  # your TestClient
    rejected=REJECTED_APPLICANT,  # a JSON body your model rejects
    approved=APPROVED_APPLICANT,  # a JSON body your model approves
    decimals=policy.api_guard.output_decimals,
    body_limit=MAX_BODY_BYTES,  # your configured limit (None skips the 413 check)
    max_paths=policy.recourse.max_paths,
)
```

It raises one `AssertionError` listing **every** problem (`run_recourse_contract` returns the list
instead). It checks: 200 and a valid `RecourseResult` for a rejected applicant, a warranty on every
path, only registered message keys with exactly their parameters, `from`/`to` JSON names, rounded
scores, the `recourse.status.low_warranty` message first when relevant, an identical repeat answer,
`/v1/decisions` attaching the cached recourse (never for an approved applicant), 409/422/400/413
with keyed error bodies that never echo applicant values, and the OpenAPI description. It runs
green against the reference app (`tests/contract/test_recourse_contract_golden.py`), and the same file
proves it fails for ten deliberate defects (wrong status, unregistered key, prose in params, unrounded
cost, missing warranty, wrong step names, prose error body, 422 without the field, decisions forgetting
the recourse, OpenAPI without the route). **It tests our side of the shape; it does not replace
schemathesis fuzzing of `contracts/openapi.json` (rules, section 7).**

## Extraction guard

Repeated recourse queries can leak the model. The service rounds outputs, but **per-key and per-IP
rate limits and burst throttling on `/v1/recourse` are M4's** (rules, section 5.6).

## Pairing checklist (about 30 minutes)

1. M3's loader returns the bundle (the six attributes above); `RecourseAssets.from_bundle` and the
   service are built at start-up.
2. Start the API; `POST /v1/decisions` with a rejected applicant, then `POST /v1/recourse` with the
   same body. Expect `status` in `feasible | low_warranty | no_feasible_path`, paths with
   `warranty`, and keyed messages only (no prose).
3. `POST /v1/decisions` again: `recourse` is now filled (served from the cache); an approved
   applicant still has `recourse: null`; `/v1/recourse` on an approved applicant returns 409.
4. Confirm the UI shows the keys M2 added from `contracts/emitted_keys.json`.
5. Acceptance (G1): UI -> API -> model -> SHAP -> one path -> UI works from `make demo`, on your
   machine and on a teammate's.

## Still open before this runs on real data

* M3's bundle loader and the K-member warranty ensemble (handoff H2 / H8; requirements in
  `docs/bundle-format.md`). The reference code runs against analytic and LightGBM test models.
* M4's config source for the cache size and body limit, and the rate limits.
