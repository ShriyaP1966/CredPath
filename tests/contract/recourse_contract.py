"""Reusable contract checks for the recourse part of the API (for Member 4 to run).

Point these at any HTTP client with ``.post(url, json=... | content=...)`` and ``.get(url)`` that
returns objects with ``.status_code``, ``.json()`` and ``.text`` (FastAPI's ``TestClient`` does).
They check the promises in ``contracts/api-draft.md`` and ``docs/api-integration.md``:

* ``POST /v1/recourse`` for a rejected applicant returns 200 with a valid ``RecourseResult``:
  warranty on every path, only registered message keys with exactly their parameters (keys and
  numbers, never prose), ``from``/``to`` JSON names, scores rounded to the policy precision, the
  ``recourse.status.low_warranty`` message first when the status is ``low_warranty``, and an
  identical answer when repeated;
* an approved applicant gets 409 ``error.applicant_not_rejected``; a bad field 422
  ``error.invalid_input`` (naming the field); bad JSON 400 ``error.invalid_json``; an oversized body
  413 ``error.body_too_large``; error bodies are ``{"errors": [{"key", "params"}]}`` and never echo
  applicant values;
* ``POST /v1/decisions`` attaches the cached recourse to a rejected applicant (and never to an
  approved one);
* the OpenAPI document describes ``POST /v1/recourse`` with the status codes above.

Usage::

    from tests.contract.recourse_contract import assert_recourse_contract
    assert_recourse_contract(client, rejected=..., approved=..., decimals=..., body_limit=...)

``run_recourse_contract`` returns the list of problems instead of raising.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from credpath.common.models import DecisionResponse, KeyedMessage, RecourseResult, RecourseStatus
from credpath.recourse.keys import ALL_KEYS, KEY_STATUS_LOW_WARRANTY, PARAMS_BY_KEY

STEP_JSON_KEYS = {"feature", "from", "to", "lead_time_months", "cost"}
UNKNOWN_FIELD = "credpath_unknown_field"
# Applicant values shorter than this are too likely to appear in an error body by coincidence.
_ECHO_MIN_LENGTH = 5


def _messages(result: RecourseResult) -> list[KeyedMessage]:
    out = list(result.reason_keys)
    for path in result.paths:
        out += [s.message for s in path.steps if s.message is not None]
        out += [m.message for m in path.roadmap if m.message is not None]
    return out


def _error_shape(body: Any, expected_key: str | None, where: str) -> list[str]:
    problems: list[str] = []
    errors = body.get("errors") if isinstance(body, dict) else None
    if not isinstance(errors, list) or not errors:
        return [f"{where}: body must be {{'errors': [{{'key', 'params'}}]}}, got {body!r}"]
    first = errors[0]
    if not isinstance(first, dict) or set(first) != {"key", "params"}:
        problems.append(f"{where}: each error must have exactly 'key' and 'params'")
    elif expected_key is not None and first["key"] != expected_key:
        problems.append(f"{where}: expected key {expected_key!r}, got {first['key']!r}")
    return problems


def _echoes(applicant: dict[str, Any], response: Any) -> list[str]:
    text = response.text
    leaked = [
        name
        for name, value in applicant.items()
        if len(str(value)) >= _ECHO_MIN_LENGTH and str(value) in text
    ]
    return [f"error body echoes the applicant's {name}" for name in leaked]


def run_recourse_contract(
    client: Any,
    *,
    rejected: dict[str, Any],
    approved: dict[str, Any],
    decimals: int,
    body_limit: int | None = None,
    max_paths: int | None = None,
) -> list[str]:
    """Run every check; return human-readable problems (empty means the contract holds)."""
    problems: list[str] = []

    # ---- POST /v1/recourse, rejected applicant ----
    response = client.post("/v1/recourse", json=rejected)
    result: RecourseResult | None = None
    if response.status_code != 200:
        problems.append(
            f"recourse for a rejected applicant: expected 200, got {response.status_code}"
        )
    else:
        body = response.json()
        try:
            result = RecourseResult.model_validate(body)
        except ValidationError as exc:
            problems.append(f"response is not a valid RecourseResult: {exc.errors()[0]['msg']}")
        if result is not None:
            for number, path in enumerate(body.get("paths", [])):
                for step in path.get("steps", []):
                    if not set(step) >= STEP_JSON_KEYS or "from_value" in step:
                        problems.append(
                            f"path {number}: steps must use the JSON keys {sorted(STEP_JSON_KEYS)}"
                        )
            if max_paths is not None and len(result.paths) > max_paths:
                problems.append(f"more than max_paths={max_paths} paths returned")
            for message in _messages(result):
                if message.key not in ALL_KEYS:
                    problems.append(
                        f"unregistered message key {message.key!r} (contracts/emitted_keys.json)"
                    )
                elif set(message.params) != set(PARAMS_BY_KEY[message.key]):
                    problems.append(
                        f"message {message.key!r} has parameters {sorted(message.params)}"
                    )
            if result.status is not RecourseStatus.NO_FEASIBLE_PATH:
                for number, path in enumerate(result.paths):
                    if path.warranty is None:
                        problems.append(f"path {number}: warranty is missing")
                    else:
                        fields = (path.warranty.value, path.warranty.ci_low, path.warranty.ci_high)
                        if any(round(v, decimals) != v for v in fields):
                            problems.append(
                                f"path {number}: warranty not rounded to {decimals} decimals"
                            )
            for number, path in enumerate(result.paths):
                if (
                    round(path.cost, decimals) != path.cost
                    or round(path.predicted_risk, decimals) != path.predicted_risk
                ):
                    problems.append(f"path {number}: cost/risk not rounded to {decimals} decimals")
            if result.status is RecourseStatus.LOW_WARRANTY and (
                not result.reason_keys or result.reason_keys[0].key != KEY_STATUS_LOW_WARRANTY
            ):
                problems.append(
                    f"low_warranty results must start with the {KEY_STATUS_LOW_WARRANTY!r} message"
                )
            if result.status is RecourseStatus.NO_FEASIBLE_PATH and result.paths:
                problems.append("no_feasible_path results must not contain paths")
            if client.post("/v1/recourse", json=rejected).json() != body:
                problems.append("repeating the same request must return an identical body")

    # ---- /v1/decisions links to the cached recourse ----
    decision = client.post("/v1/decisions", json=rejected)
    if decision.status_code != 200:
        problems.append(
            f"/v1/decisions for a rejected applicant: expected 200, got {decision.status_code}"
        )
    else:
        try:
            parsed = DecisionResponse.model_validate(decision.json())
            if parsed.decision.decision.value != "rejected":
                problems.append("the 'rejected' test applicant was not rejected by /v1/decisions")
            elif result is not None and parsed.recourse != result:
                problems.append(
                    "/v1/decisions must attach the cached recourse after /v1/recourse ran"
                )
        except ValidationError as exc:
            problems.append(
                f"/v1/decisions is not a valid DecisionResponse: {exc.errors()[0]['msg']}"
            )
    approved_decision = client.post("/v1/decisions", json=approved)
    if (
        approved_decision.status_code == 200
        and approved_decision.json().get("recourse") is not None
    ):
        problems.append("an approved applicant must never carry recourse")

    # ---- errors ----
    conflict = client.post("/v1/recourse", json=approved)
    if conflict.status_code != 409:
        problems.append(f"approved applicant: expected 409, got {conflict.status_code}")
    else:
        problems += _error_shape(conflict.json(), "error.applicant_not_rejected", "409")
        problems += _echoes(approved, conflict)
    invalid = client.post("/v1/recourse", json={**rejected, UNKNOWN_FIELD: 1})
    if invalid.status_code != 422:
        problems.append(f"unknown field: expected 422, got {invalid.status_code}")
    else:
        problems += _error_shape(invalid.json(), "error.invalid_input", "422")
        params = invalid.json()["errors"][0].get("params", {})
        if params.get("field") != UNKNOWN_FIELD or "reason" not in params:
            problems.append("422 params must name the 'field' and give a 'reason'")
    bad_json = client.post("/v1/recourse", content=b"{not json")
    if bad_json.status_code != 400:
        problems.append(f"invalid JSON: expected 400, got {bad_json.status_code}")
    else:
        problems += _error_shape(bad_json.json(), "error.invalid_json", "400")
    if body_limit is not None:
        large = client.post("/v1/recourse", content=b" " * (body_limit + 1))
        if large.status_code != 413:
            problems.append(f"oversized body: expected 413, got {large.status_code}")
        else:
            problems += _error_shape(large.json(), "error.body_too_large", "413")

    # ---- OpenAPI ----
    spec = client.get("/openapi.json").json()
    operation = spec.get("paths", {}).get("/v1/recourse", {}).get("post")
    if operation is None:
        problems.append("OpenAPI must describe POST /v1/recourse")
    else:
        missing = {"400", "409", "422", "500"} - set(operation.get("responses", {}))
        if body_limit is not None:
            missing |= {"413"} - set(operation.get("responses", {}))
        if missing:
            problems.append(
                f"OpenAPI is missing response codes {sorted(missing)} for POST /v1/recourse"
            )
        if "requestBody" not in operation:
            problems.append("OpenAPI must describe the request body of POST /v1/recourse")
    return problems


def assert_recourse_contract(client: Any, **kwargs: Any) -> None:
    """Like :func:`run_recourse_contract` but raises one ``AssertionError`` with every problem."""
    problems = run_recourse_contract(client, **kwargs)
    if problems:
        raise AssertionError("recourse API contract violations:\n  - " + "\n  - ".join(problems))
