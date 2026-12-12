"""Safe expressions: correct on good formulas, loud and harmless on hostile ones."""

from __future__ import annotations

import contextlib
import os
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from credpath.common.errors import FormulaError, FormulaEvaluationError
from credpath.common.safe_expr import SAFE_FUNCTIONS, compile_formula

finite = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False)
positive = st.floats(min_value=1e-3, max_value=1e6, allow_nan=False, allow_infinity=False)


# ---- good formulas ----------------------------------------------------------------------------


def test_ratio() -> None:
    f = compile_formula("a / b", ["a", "b"])
    assert f.evaluate({"a": 1.0, "b": 4.0}) == 0.25


@pytest.mark.parametrize(
    ("formula", "inputs", "values", "expected"),
    [
        ("(a + b) * 2", ["a", "b"], {"a": 1, "b": 2}, 6.0),
        ("a - b / 2 + 3", ["a", "b"], {"a": 10, "b": 4}, 11.0),
        ("a ** 2", ["a"], {"a": 3}, 9.0),
        ("a % 3", ["a"], {"a": 10}, 1.0),
        ("a // 3", ["a"], {"a": 10}, 3.0),
        ("-a", ["a"], {"a": 2}, -2.0),
        ("a if a > b else b", ["a", "b"], {"a": 1, "b": 5}, 5.0),
        ("a > 0 and b > 0", ["a", "b"], {"a": 1, "b": 1}, 1.0),
        ("a > 0 or b > 0", ["a", "b"], {"a": -1, "b": -1}, 0.0),
        ("abs(a)", ["a"], {"a": -4}, 4.0),
        ("min(a, b)", ["a", "b"], {"a": 4, "b": 2}, 2.0),
        ("max(a, b)", ["a", "b"], {"a": 4, "b": 2}, 4.0),
        ("sqrt(a)", ["a"], {"a": 9}, 3.0),
        ("log(a)", ["a"], {"a": 1}, 0.0),
        ("a + 1.5", ["a"], {"a": 1}, 2.5),
    ],
)
def test_supported_constructs(
    formula: str, inputs: list[str], values: dict[str, float], expected: float
) -> None:
    assert compile_formula(formula, inputs).evaluate(values) == pytest.approx(expected)


def test_derived_value_updates_when_inputs_change() -> None:
    f = compile_formula("balance / limit", ["balance", "limit"])
    assert f.evaluate({"balance": 100, "limit": 1000}) == pytest.approx(0.1)
    assert f.evaluate({"balance": 500, "limit": 1000}) == pytest.approx(0.5)


# ---- hostile formulas: rejected with a clear error, nothing executes ---------------------------

MALICIOUS: dict[str, tuple[str, list[str]]] = {
    "import_statement": ("import os", ["a"]),
    "import_via_dunder": ("__import__('os').system('echo pwned')", ["a"]),
    "attribute_access": ("a.real", ["a"]),
    "dunder_attribute": ("a.__class__", ["a"]),
    "class_escape": ("().__class__.__bases__[0].__subclasses__()", ["a"]),
    "subscript": ("a[0]", ["a"]),
    "string_literal": ("'abc'", ["a"]),
    "bytes_literal": ("b'abc' + a", ["a"]),
    "fstring": ("f'{a}'", ["a"]),
    "lambda": ("(lambda: 1)() + a", ["a"]),
    "list_comprehension": ("[x for x in a]", ["a"]),
    "generator": ("sum(x for x in a)", ["a"]),
    "list_literal": ("[a]", ["a"]),
    "dict_literal": ("{a: 1}", ["a"]),
    "tuple_literal": ("(a, 1)", ["a"]),
    "walrus": ("(x := a)", ["a"]),
    "exec_call": ("exec(a)", ["a"]),
    "eval_call": ("eval(a)", ["a"]),
    "open_call": ("open(a)", ["a"]),
    "getattr_call": ("getattr(a, a)", ["a"]),
    "unknown_function": ("foo(a)", ["a"]),
    "call_on_expression": ("(a)(1)", ["a"]),
    "keyword_argument": ("max(a, b=1)", ["a"]),
    "unknown_name": ("a + zzz", ["a"]),
    "dunder_name": ("__builtins__", ["a"]),
    "private_name": ("_secret + a", ["a", "_secret"]),
    "complex_literal": ("1j + a", ["a"]),
    "none_literal": ("None", ["a"]),
    "membership": ("a in a", ["a"]),
    "identity": ("a is a", ["a"]),
    "bitwise": ("a & a", ["a"]),
    "invert": ("~a", ["a"]),
    "shift": ("a << 2", ["a"]),
    "statement": ("a = 1", ["a"]),
    "two_statements": ("a; a", ["a"]),
    "empty": ("", ["a"]),
    "unused_input": ("a", ["a", "b"]),
    "function_name_as_variable": ("max + a", ["a"]),
    "input_shadows_function": ("max + 1", ["max"]),
    "repeated_input": ("a + a", ["a", "a"]),
    "no_inputs": ("1 + 1", []),
}


@pytest.mark.parametrize("case", sorted(MALICIOUS))
def test_malicious_or_invalid_formula_is_rejected(case: str) -> None:
    formula, inputs = MALICIOUS[case]
    with pytest.raises(FormulaError, match="formula"):
        compile_formula(formula, inputs)


def test_malicious_formula_never_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """Even if rejection were somehow skipped, prove nothing was executed along the way."""
    calls: list[str] = []
    monkeypatch.setattr(os, "system", lambda cmd: calls.append(str(cmd)))
    marker = tmp_path / "pwned.txt"
    for formula in (
        "__import__('os').system('echo pwned')",
        f"__import__('builtins').open({str(marker)!r}, 'w')",
        "import os",
    ):
        with pytest.raises(FormulaError):
            compile_formula(formula, ["a"])
    assert calls == []
    assert not marker.exists()


def test_error_message_names_the_problem() -> None:
    with pytest.raises(FormulaError, match=r"Attribute is not allowed"):
        compile_formula("a.real", ["a"])
    with pytest.raises(FormulaError, match=r"only these functions may be called"):
        compile_formula("foo(a)", ["a"])
    with pytest.raises(FormulaError, match=r"unknown name 'zzz'"):
        compile_formula("a + zzz", ["a"])
    with pytest.raises(FormulaError, match=r"not a valid expression"):
        compile_formula("import os", ["a"])


def test_function_allow_list_is_tiny_and_read_only() -> None:
    assert set(SAFE_FUNCTIONS) == {"abs", "min", "max", "sqrt", "log"}
    with pytest.raises(TypeError):
        SAFE_FUNCTIONS["evil"] = print  # type: ignore[index]


def test_huge_power_is_refused_not_computed() -> None:
    f = compile_formula("a ** b", ["a", "b"])
    with pytest.raises(FormulaEvaluationError):
        f.evaluate({"a": 10, "b": 10**9})


def test_deeply_nested_formula_does_not_crash_the_process() -> None:
    formula = "(" * 500 + "a" + ")" * 500
    # Either compiling or a clear FormulaError is fine; an uncaught crash is not.
    with contextlib.suppress(FormulaError):
        compile_formula(formula, ["a"])


# ---- evaluation failures ----------------------------------------------------------------------


def test_division_by_zero_is_a_clear_error() -> None:
    f = compile_formula("a / b", ["a", "b"])
    with pytest.raises(FormulaEvaluationError, match="failed"):
        f.evaluate({"a": 1, "b": 0})


def test_missing_input_is_a_clear_error() -> None:
    f = compile_formula("a / b", ["a", "b"])
    with pytest.raises(FormulaEvaluationError, match="missing inputs"):
        f.evaluate({"a": 1})


@pytest.mark.parametrize("formula", ["sqrt(a)", "log(a)"])
def test_non_finite_result_is_an_error(formula: str) -> None:
    f = compile_formula(formula, ["a"])
    with pytest.raises(FormulaEvaluationError, match="non-finite"):
        f.evaluate({"a": -1})


def test_wrong_arity_is_an_error() -> None:
    f = compile_formula("min(a)", ["a"])
    with pytest.raises(FormulaEvaluationError):
        f.evaluate({"a": 1})


# ---- vectorised evaluation --------------------------------------------------------------------


def test_frame_evaluation_matches_rowwise_for_arithmetic() -> None:
    frame = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})
    f = compile_formula("a / b + 1", ["a", "b"])
    expected = [f.evaluate({"a": r.a, "b": r.b}) for r in frame.itertuples()]
    np.testing.assert_allclose(f.evaluate_frame(frame), expected)


def test_frame_evaluation_falls_back_for_conditionals() -> None:
    frame = pd.DataFrame({"a": [1.0, -2.0, 3.0]})
    f = compile_formula("a if a > 0 else 0 - a", ["a"])
    np.testing.assert_allclose(f.evaluate_frame(frame), [1.0, 2.0, 3.0])
    g = compile_formula("a > 0 and a < 2", ["a"])
    np.testing.assert_allclose(g.evaluate_frame(frame), [1.0, 0.0, 0.0])


def test_frame_division_by_zero_reports_the_row() -> None:
    frame = pd.DataFrame({"a": [1.0, 1.0], "b": [2.0, 0.0]})
    with pytest.raises(FormulaEvaluationError, match="row 1"):
        compile_formula("a / b", ["a", "b"]).evaluate_frame(frame)


def test_frame_missing_column() -> None:
    with pytest.raises(FormulaEvaluationError, match="missing columns"):
        compile_formula("a / b", ["a", "b"]).evaluate_frame(pd.DataFrame({"a": [1.0]}))


def test_frame_empty() -> None:
    out = compile_formula("a / b", ["a", "b"]).evaluate_frame(
        pd.DataFrame({"a": [], "b": []}, dtype=float)
    )
    assert out.shape == (0,)


def test_frame_evaluation_does_not_mutate_input() -> None:
    frame = pd.DataFrame({"a": [1.0, 2.0], "b": [3.0, 4.0]})
    before = frame.copy()
    compile_formula("a * b", ["a", "b"]).evaluate_frame(frame)
    pd.testing.assert_frame_equal(frame, before)


@given(st.lists(st.tuples(finite, positive, finite), min_size=1, max_size=20))
def test_vectorised_equals_rowwise(rows: list[tuple[float, float, float]]) -> None:
    frame = pd.DataFrame(rows, columns=["a", "b", "c"])
    f = compile_formula("(a + c) / b - a * 2", ["a", "b", "c"])
    rowwise = [f.evaluate({"a": a, "b": b, "c": c}) for a, b, c in rows]
    np.testing.assert_allclose(f.evaluate_frame(frame), rowwise, rtol=1e-9, atol=1e-9)


@given(finite, positive)
def test_ratio_matches_python(a: float, b: float) -> None:
    assert compile_formula("a / b", ["a", "b"]).evaluate({"a": a, "b": b}) == a / b
