"""Canonical JSON / SHA-256 helpers."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from credpath.common.hashing import canonical_hash, canonical_json_bytes, sha256_hex

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(), inner, max_size=4),
    max_leaves=12,
)  # fmt: skip


def test_known_vector() -> None:
    assert sha256_hex(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_key_order_and_whitespace_do_not_matter() -> None:
    assert canonical_json_bytes({"b": 1, "a": [1, 2]}) == b'{"a":[1,2],"b":1}'
    assert canonical_hash({"a": 1, "b": 2}) == canonical_hash({"b": 2, "a": 1})


def test_non_ascii_is_utf8_not_escaped() -> None:
    assert canonical_json_bytes({"k": "é"}) == '{"k":"é"}'.encode()


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match=r"Out of range|nan|inf"):
        canonical_json_bytes({"x": bad})


@given(json_values)
def test_hash_is_deterministic_and_hex(value: object) -> None:
    first = canonical_hash(value)
    assert first == canonical_hash(value)
    assert len(first) == 64
    assert first == first.lower()


@given(st.dictionaries(st.text(max_size=5), st.integers(), max_size=6))
def test_dict_insertion_order_irrelevant(d: dict[str, int]) -> None:
    reversed_d = dict(reversed(list(d.items())))
    assert canonical_hash(d) == canonical_hash(reversed_d)
