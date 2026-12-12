"""Run the reusable recourse API contract on the reference app; prove it catches defects."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.contract.recourse_contract import assert_recourse_contract, run_recourse_contract
from tests.support.api_examples import ReferenceApi

pytestmark = pytest.mark.slow


class Tampered:
    """Wraps a client and lets a test corrupt chosen responses (to prove the checks bite)."""

    class Response:
        def __init__(self, inner: Any, status: int | None, body: Any) -> None:
            self.status_code = inner.status_code if status is None else status
            self._body = body
            self.text = str(body)

        def json(self) -> Any:
            return copy.deepcopy(self._body)

    def __init__(self, client: Any, rewrite: Any) -> None:
        self._client = client
        self._rewrite = rewrite

    def post(self, url: str, **kwargs: Any) -> Any:
        real = self._client.post(url, **kwargs)
        try:
            body = real.json()
        except ValueError:
            body = None
        status, new_body = self._rewrite("POST", url, kwargs, real.status_code, body)
        return Tampered.Response(real, status, new_body)

    def get(self, url: str) -> Any:
        real = self._client.get(url)
        status, new_body = self._rewrite("GET", url, {}, real.status_code, real.json())
        return Tampered.Response(real, status, new_body)


@pytest.fixture(scope="module")
def api() -> ReferenceApi:
    return ReferenceApi()


def contract(api: ReferenceApi, client: Any) -> list[str]:
    return run_recourse_contract(
        client,
        rejected=api.rejected,
        approved=api.approved,
        decimals=api.decimals,
        body_limit=api.body_limit,
        max_paths=api.policy.recourse.max_paths,
    )


def test_the_reference_app_satisfies_the_contract(api: ReferenceApi) -> None:
    assert_recourse_contract(
        api.client,
        rejected=api.rejected,
        approved=api.approved,
        decimals=api.decimals,
        body_limit=api.body_limit,
        max_paths=api.policy.recourse.max_paths,
    )


def untouched(_m: str, _u: str, _k: dict[str, Any], status: int, body: Any) -> tuple[int, Any]:
    return status, body


def test_a_pass_through_wrapper_changes_nothing(api: ReferenceApi) -> None:
    assert contract(api, Tampered(api.client, untouched)) == []


DEFECTS = {
    "wrong status for an approved applicant": lambda m, u, k, s, b: (
        (200, b) if (u == "/v1/recourse" and s == 409) else (s, b)
    ),
    "unregistered message key": lambda m, u, k, s, b: (
        (
            s,
            _edit(
                b, lambda d: d["paths"][0]["steps"][0]["message"].__setitem__("key", "made.up_key")
            ),
        )
        if (u == "/v1/recourse" and s == 200 and b and b.get("paths"))
        else (s, b)
    ),
    "prose instead of params": lambda m, u, k, s, b: (
        (
            s,
            _edit(
                b,
                lambda d: d["paths"][0]["steps"][0]["message"]["params"].__setitem__(
                    "text", "Lower your balance"
                ),
            ),
        )
        if (u == "/v1/recourse" and s == 200 and b and b.get("paths"))
        else (s, b)
    ),
    "cost not rounded": lambda m, u, k, s, b: (
        (s, _edit(b, lambda d: d["paths"][0].__setitem__("cost", 1.23456789)))
        if (u == "/v1/recourse" and s == 200 and b and b.get("paths"))
        else (s, b)
    ),
    "missing warranty": lambda m, u, k, s, b: (
        (s, _edit(b, lambda d: d["paths"][0].__setitem__("warranty", None)))
        if (u == "/v1/recourse" and s == 200 and b and b.get("paths"))
        else (s, b)
    ),
    "step uses from_value": lambda m, u, k, s, b: (
        (s, _edit(b, lambda d: d["paths"][0]["steps"][0].__setitem__("from_value", 1)))
        if (u == "/v1/recourse" and s == 200 and b and b.get("paths"))
        else (s, b)
    ),
    "error body with prose": lambda m, u, k, s, b: (
        (s, {"detail": "Applicant already approved"})
        if (u == "/v1/recourse" and s == 409)
        else (s, b)
    ),
    "422 without the field name": lambda m, u, k, s, b: (
        (s, {"errors": [{"key": "error.invalid_input", "params": {}}]})
        if (u == "/v1/recourse" and s == 422)
        else (s, b)
    ),
    "decisions forgets cached recourse": lambda m, u, k, s, b: (
        (s, _edit(b, lambda d: d.__setitem__("recourse", None)))
        if (
            u == "/v1/decisions"
            and s == 200
            and b
            and b.get("decision", {}).get("decision") == "rejected"
        )
        else (s, b)
    ),
    "openapi lacks the route": lambda m, u, k, s, b: (
        (s, {"paths": {}}) if u == "/openapi.json" else (s, b)
    ),
}


def _edit(body: Any, change: Any) -> Any:
    clone = copy.deepcopy(body)
    change(clone)
    return clone


@pytest.mark.parametrize("defect", sorted(DEFECTS))
def test_the_contract_catches_each_defect(api: ReferenceApi, defect: str) -> None:
    problems = contract(api, Tampered(api.client, DEFECTS[defect]))
    assert problems, f"the contract did not notice: {defect}"
