# ADR 0001: Derived-feature formulas run in a two-layer sandbox, never `eval`

* Status: Accepted by the lead, 2026-12-10. Producer: Member 1 (`common/safe_expr.py`).
* Related rules: no `eval`/`exec` (rules, section 5.3), bring-your-own-model.

## Context
A feature schema may declare a derived feature, for example a ratio of two inputs. The schema YAML
is configuration that a user can supply when onboarding their own model, so a formula must be treated
as hostile input: it could try to import a module, reach `__class__`, read a file or run forever.
Derived features also have to be recomputed thousands of times inside the recourse search, so the
evaluator must be fast and vectorisable.

## Decision
1. **Static allow-list first** (`ast` parse): only arithmetic, comparisons, boolean logic,
   `a if c else b`, numeric literals, the **declared input names** and calls to five whitelisted
   numeric functions (`abs`, `min`, `max`, `sqrt`, `log`). Everything else (attribute access,
   subscripts, strings, lambdas, comprehensions, f-strings, walrus, imports, dunder or private names,
   unknown names) is rejected with a clear `FormulaError` before anything runs.
2. **Sandboxed evaluator second**: `simpleeval` with a names-only context and only the whitelisted
   functions.
3. **Defence in depth in the contract**: the JSON Schema pattern for `derived.formula` already
   forbids quotes, brackets, a dot next to a letter, and `__`.
4. Every declared input must be used and every used name declared; results must be finite (division by
   zero is an error, never `inf`); formulas evaluate vectorised on arrays and fall back to row-wise for
   `if`/`and`/`or`.
5. The function allow-list is a read-only code constant (each entry is a vetted callable), not
   configuration.

## Consequences
* Malicious formulas are rejected with a specific message; tests assert that nothing runs (for
  example `os.system` is never called).
* Expressiveness is deliberately small. Adding a function is a security-reviewed code change.
* The conditional fallback is slower than the vectorised path; typical ratio formulas stay vectorised.
* `simpleeval` ships no type information, so it has a narrow mypy exemption.

## Alternatives considered
* `eval`/`exec` with restricted globals: rejected, known escapes.
* `simpleeval` alone: it blocks dunder and underscore names but still allows attribute access on
  the values it is given (checked: `a.real` evaluates to a number); the explicit AST allow-list is
  stricter and gives better error messages.
* `sympy`/`numexpr` parsers: heavier dependencies and larger attack surface for little benefit.
