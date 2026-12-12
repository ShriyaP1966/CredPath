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
| `POST /v1/recourse` (P) | applicant map | `RecourseResult` (or a job id polled over SSE) | Slow path, async, cached by input hash + bundle hash + config hash. |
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
