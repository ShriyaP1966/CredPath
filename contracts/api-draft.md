# API draft (contracts v0.1)

Owner of the implementation and of the generated `contracts/openapi.json`: Member 4.
Owner of the payload shapes below: Member 1 (`credpath.common.models`). This page fixes the
**shapes and semantics**; Member 4 decides transport details and records them in `openapi.json`.
Only the first three endpoints are named in the plan documents; the rest are proposals marked (P).

## Conventions

* All bodies are JSON validated by Pydantic v2 models with `extra="forbid"`.
* Applicant payloads are `{feature_name: value}` maps whose fields, types and bounds come from
  `GET /v1/schema`. The server builds its validator from the schema at runtime; no field names
  are hardcoded.
* Text is never sent: only `KeyedMessage` (`key` + `params`). Clients translate with locale files.
* Risk-like numbers in responses are rounded to `policy.api_guard.output_decimals`.
* Every cached or logged result carries `Provenance` (model version, bundle hash, config hash,
  timestamp).
* `RecourseStep` serialises its fields as `from` / `to`.
* Error bodies carry a `KeyedMessage` (P).

## Endpoints

| Method + path | Request | Response | Notes |
|---|---|---|---|
| `GET /healthz` | none | `{"status": "ok"}` | Liveness. |
| `GET /v1/schema` | none | the active feature schema (parsed YAML as JSON) | UI forms are built from this. |
| `POST /v1/decisions` | applicant map | `DecisionResponse` | Fast path: decision (+ explanation). `recourse` is filled when ready, or fetched through the slow path. |
| `POST /v1/recourse` | applicant map | `RecourseResult` (rounded; a job id polled over SSE later) | Slow path. Synchronous for G1, cached by input hash + bundle hash + config hash. 409 `error.applicant_not_rejected` for an approved applicant. See `docs/api-integration.md`. |
| `GET /v1/audit/verify` (P) | none | chain status + first broken `seq`, if any | Hash-chain check for the console. |
| `GET /v1/evidence` (P) | none | contents of `reports/metrics.json` | Evidence page reads generated numbers only. |

## Payload models

| Name | Where | Used in |
|---|---|---|
| `DecisionResponse` | `common/models.py` | `POST /v1/decisions` |
| `Decision`, `Explanation` | `common/models.py` | inside `DecisionResponse` |
| `RecourseResult`, `RecoursePath`, `RecourseStep`, `Warranty` | `common/models.py` | `recourse` field / slow path |
| `AuditRecord` | `common/models.py` | audit chain storage and verification |

## Warranty fields (handoff H9, live at B+18)

`recourse.paths[i].warranty` is `null` until the warranty engine is live, then contains `value`,
`ci_low`, `ci_high`, `model_shift_validity`, `noise_validity`, `n_models`, `n_noise`. Rerunning the
same applicant yields identical values (seeded, cached).

## Audit hash chain

`record_hash` = SHA-256 (hex) of `credpath.common.hashing.canonical_json_bytes` applied to the
record serialised with aliases **without** the `record_hash` field. `seq == 0` has no `prev_hash`;
every later record's `prev_hash` equals the previous `record_hash`. Records store hashes only,
never raw applicant data.

## Recourse semantics (v0.1.4)

* `POST /v1/decisions` stays fast: for a rejected applicant it includes `recourse` **only if** a
  previous `POST /v1/recourse` for the same input, bundle and config already cached it; otherwise
  `recourse` is `null` and the client calls `/v1/recourse`.
* `POST /v1/recourse` returns a rounded `RecourseResult` with statuses `feasible`,
  `low_warranty` (first reason key `recourse.status.low_warranty`) or `no_feasible_path`, each path
  carrying a `Warranty` (robustness under an assumed noise model; never "guarantee").
* Responses never contain prose or applicant values in error bodies: `{"errors": [{"key", "params"}]}`.
* Proposed error keys (M4 owns the registry): `error.applicant_not_rejected` (409),
  `error.recourse_unavailable`, `error.derived_feature_failed`, `error.model_output_invalid` (500).

