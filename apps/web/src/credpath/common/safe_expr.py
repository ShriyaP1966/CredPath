"""Safe evaluation of derived-feature formulas (for example a ratio of two inputs).

Formulas come from schema YAML files, which for bring-your-own-model are user supplied, so they are
treated as hostile. Two independent layers protect the process; never use ``eval``/``exec``:

1. **Static allow-list.** :func:`compile_formula` parses the text with ``ast`` and accepts only
   arithmetic, comparisons, boolean logic, ``a if c else b``, numeric literals, the *declared input
   names*, and calls to a tiny whitelist of numeric functions. Attribute access, subscripts, string
   literals, lambdas, comprehensions, f-strings, walrus, imports, dunder/private names and any
   unknown name are rejected with a clear :class:`FormulaError` before anything runs.
2. **Sandboxed evaluator.** Evaluation uses ``simpleeval`` with a names-only context (just the
   input values) and only the whitelisted functions.

Semantics: a result must be a finite number. Division by zero, overflow, or NaN/inf are reported as
:class:`FormulaEvaluationError` rather than propagating silently into a model.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from simpleeval import InvalidExpression, SimpleEval

from credpath.common.errors import FormulaError, FormulaEvaluationError

# Security allow-list (code, not config, because each entry is a vetted callable). numpy ufuncs
# work on scalars and arrays alike, so the same formula can be evaluated vectorised.
SAFE_FUNCTIONS: Mapping[str, Callable[..., Any]] = MappingProxyType(
    {
        "abs": np.abs,
        "min": np.minimum,
        "max": np.maximum,
        "sqrt": np.sqrt,
        "log": np.log,
    }
)

_ALLOWED_NODES: tuple[type[ast.AST], ...] = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Constant,
    ast.Name,
    ast.Call,
    ast.Load,
    # operators
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
)
_ALLOWED_LITERAL_TYPES = (int, float, bool)


def _fail(formula: str, reason: str) -> FormulaError:
    return FormulaError(f"unsafe or invalid formula {formula!r}: {reason}")


def _check_tree(formula: str, tree: ast.Expression, inputs: frozenset[str]) -> set[str]:
    """Reject anything outside the allow-list. Returns the input names the formula uses."""
    function_name_nodes: set[int] = set()
    used: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise _fail(formula, f"{type(node).__name__} is not allowed")
        if isinstance(node, ast.Constant) and not isinstance(node.value, _ALLOWED_LITERAL_TYPES):
            raise _fail(formula, "only numeric literals are allowed (no strings or other values)")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCTIONS:
                raise _fail(
                    formula, f"only these functions may be called: {sorted(SAFE_FUNCTIONS)}"
                )
            if node.keywords:
                raise _fail(formula, "keyword arguments are not allowed")
            function_name_nodes.add(id(node.func))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and id(node) not in function_name_nodes:
            if node.id.startswith("_"):
                raise _fail(formula, f"name {node.id!r} is private/dunder and not allowed")
            if node.id not in inputs:
                raise _fail(formula, f"unknown name {node.id!r} (not a declared input)")
            used.add(node.id)
    return used


@dataclass(frozen=True)
class SafeFormula:
    """A validated formula bound to its declared inputs. Build with :func:`compile_formula`."""

    formula: str
    inputs: tuple[str, ...]

    def evaluate(self, values: Mapping[str, float]) -> float:
        """Evaluate for one set of input values.

        Args:
            values: A number for every declared input (extra keys are ignored).

        Returns:
            The finite result as a float (comparisons give 1.0 / 0.0).

        Raises:
            FormulaEvaluationError: Missing input, division by zero, overflow, wrong arity,
                or a non-finite result.
        """
        missing = [name for name in self.inputs if name not in values]
        if missing:
            raise FormulaEvaluationError(f"formula {self.formula!r}: missing inputs {missing}")
        names = {name: values[name] for name in self.inputs}
        try:
            with np.errstate(all="ignore"):  # NaN/inf are reported below as clear errors
                result = SimpleEval(functions=dict(SAFE_FUNCTIONS), names=names).eval(self.formula)
            number = float(result)
        except (InvalidExpression, ArithmeticError, TypeError, ValueError) as exc:
            raise FormulaEvaluationError(f"formula {self.formula!r} failed: {exc}") from exc
        if not np.isfinite(number):
            raise FormulaEvaluationError(f"formula {self.formula!r} gave a non-finite result")
        return number

    def evaluate_frame(self, frame: pd.DataFrame) -> NDArray[np.float64]:
        """Evaluate for every row of ``frame`` (vectorised when the formula allows it).

        Plain arithmetic runs as one array operation. Formulas using ``if``/``and``/``or`` cannot
        be vectorised, so they fall back to row-by-row evaluation with identical semantics.

        Args:
            frame: Must contain a numeric column for every declared input.

        Returns:
            A ``float64`` array with one finite value per row.

        Raises:
            FormulaEvaluationError: Missing column, or any row gives a non-finite or failed result.
        """
        missing = [name for name in self.inputs if name not in frame.columns]
        if missing:
            raise FormulaEvaluationError(f"formula {self.formula!r}: missing columns {missing}")
        n_rows = len(frame)
        columns = {name: frame[name].to_numpy(dtype=np.float64) for name in self.inputs}
        try:
            with np.errstate(all="ignore"):
                raw = SimpleEval(functions=dict(SAFE_FUNCTIONS), names=columns).eval(self.formula)
            out = np.broadcast_to(np.asarray(raw, dtype=np.float64), (n_rows,)).copy()
        except (TypeError, ValueError):
            out = np.array(
                [
                    self.evaluate({name: float(col[i]) for name, col in columns.items()})
                    for i in range(n_rows)
                ],
                dtype=np.float64,
            )
        except (InvalidExpression, ArithmeticError) as exc:
            raise FormulaEvaluationError(f"formula {self.formula!r} failed: {exc}") from exc
        bad = np.flatnonzero(~np.isfinite(out))
        if bad.size:
            raise FormulaEvaluationError(
                f"formula {self.formula!r} gave a non-finite result at row {int(bad[0])}"
            )
        return out


def compile_formula(formula: str, inputs: Sequence[str]) -> SafeFormula:
    """Validate a formula against the allow-list and bind it to its declared inputs.

    Args:
        formula: Expression text, for example ``"balance / limit"``.
        inputs: The names the formula may use. Each must be used, none may shadow a function.

    Returns:
        A :class:`SafeFormula` ready to evaluate.

    Raises:
        FormulaError: Syntax error, any construct outside the allow-list (attribute access,
            subscripts, strings, imports, lambdas, unknown or private names, non-whitelisted
            calls), or declared inputs that are unused or collide with function names.
    """
    declared = tuple(inputs)
    if not declared:
        raise _fail(formula, "at least one input is required")
    if len(set(declared)) != len(declared):
        raise _fail(formula, "inputs must not repeat")
    clash = sorted(set(declared) & set(SAFE_FUNCTIONS))
    if clash:
        raise _fail(formula, f"inputs {clash} collide with function names")
    try:
        tree = ast.parse(formula, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise _fail(formula, f"not a valid expression ({type(exc).__name__})") from exc
    used = _check_tree(formula, tree, frozenset(declared))
    unused = sorted(set(declared) - used)
    if unused:
        raise _fail(formula, f"declared inputs not used in the formula: {unused}")
    return SafeFormula(formula=formula, inputs=declared)
