# AGENTS.md: rules for every AI coding agent working on CredPath

Applies to Claude Code, Antigravity, Aider/Continue and any other agent. Humans must follow it too.
Full rules: `docs/COMMON_RULES.md`. If this file and that one disagree, the stricter rule wins.
Rules marked **[BLOCKER]** mean a PR is not merged until fixed.

## What CredPath is

An explainable credit-decision layer for lenders. For each automated decision it (1) explains why,
(2) gives a rejected applicant a feasible path to approval with a **Recourse Warranty** (how likely
that path still works after the model is retrained or inputs are slightly off), and (3) sends
decisions with unstable reasoning to a human instead of auto-rejecting. It is a decision-support
prototype on public/synthetic data. It is **not** a certified compliance product.

## Ownership (one owner per folder; edit another member's folder only via a PR they approve)

| Path | Owner |
|---|---|
| `src/credpath/common/`, `src/credpath/recourse/`, `contracts/`, README, integration | M1 |
| `apps/web/` (React + TypeScript, locales, tokens) | M2 |
| `src/credpath/ml/`, `src/credpath/xai/`, `artifacts/`, `reports/` | M3 |
| `src/credpath/api/`, `.github/`, `scripts/check_no_hardcoding.py`, security, QA | M4 |
| `configs/` | shared; each file's owner reviews |

## Hard rules

**Rule 0 [BLOCKER]. AI agents: do not run git commands unless the lead asks you to in the current message.**

### 1. No hardcoding [BLOCKER]
If a value that should be configurable, derived or generated is typed into code, the PR is rejected.

| What | Must live in |
|---|---|
| Approval threshold, margins, min warranty, ensemble sizes, beam width, lambda, percentiles, LIME samples/seeds, review budget, rounding precision | `configs/policy.yaml` |
| Feature names, types, bounds, steps, mutability, direction, cost weights, lead times, protected flags | `configs/schemas/<dataset>.schema.yaml` |
| Dataset source, target column, split ratios, seed | `configs/datasets/<dataset>.yaml` |
| URLs, ports, origins, hostnames | environment variables (`.env`, loaded by `configs/app.yaml`) |
| Secrets (API keys, signing keys) | `.env` locally, platform secret store when deployed |
| User-facing text, in every language | `apps/web/src/locales/*.json` |
| Colors, spacing, fonts, radii | design tokens |
| Model version, bundle hash, config hash | generated into `manifest.json` at train time |
| Metrics and numbers in README/slides | generated into `reports/metrics.json` by `make report` |
| Demo applicants | sampled by script from the test split with a seed |
| Form fields in the UI | built at runtime from `GET /v1/schema` |
| Reason codes and explanation text | structured keys + numbers from the API; text from locale files |

* Python code emits **keys + numbers only** (`{key, params}`), never explanation sentences or
  f-strings with feature names. No feature names anywhere in `recourse/`: iterate the schema.
* Allowed constants: mathematical constants, HTTP status codes, loop bounds, tolerances inside
  tests. Any other magic number becomes a named constant with a one-line comment saying why.
* Mocks and stubs only in tests and dev mode, never in a production build. "Offline demo mode" is a
  replay of real recorded outputs and must show a "Recorded real output" badge.
* Swap tests before each gate: edit `policy.yaml` and behaviour changes with no code edit; switch
  to the second dataset's config and everything runs with no code edit.
* Reviewer step on every PR: search the diff for literals.

### 2. Security basics [BLOCKER]
* **No `eval`/`exec`.** Derived-feature formulas are evaluated only with `simpleeval`, a names-only
  context, no attribute access, and a tiny allow-list of functions. Test with a malicious formula.
* **No pickle/joblib** (or raw `torch.load`) for anything we did not just train ourselves. Models
  are LightGBM text files (or ONNX) plus JSON. Verify SHA-256 against `manifest.json` before
  loading. Bring-your-own-model never accepts pickles.
* No secrets in git, prompts, screenshots, issues or commits. `.env` is git-ignored; `.env.example`
  lists names only. Never put real data in prompts.
* Validate every input with Pydantic v2 (`extra="forbid"`, bounds from the schema, string length
  limits, body-size limit).
* Logs are structured, with no secrets and no raw applicant records (IDs and hashes only).
* Pin exact dependency versions; review a new dependency's license and maintenance before adding.

### 3. Zero cost [BLOCKER]
Everything must work at ₹0 with no credit/debit card, UPI mandate or trial that converts to paid.
If a signup screen asks for a card, stop and pick another service. One person, one account; no
shared paid logins. Do not use Hugging Face Docker/Gradio Spaces or Gemini CLI free sign-in.

### 4. Honesty
* No fake results: every number on screen, in the README or in slides comes from code that can be
  re-run. Report negative benchmark results too.
* Say "supports audit-readiness", never "compliant", "certified", "bank-grade" or "RBI-approved".
* The Recourse Warranty is **robustness under an assumed noise model**, an estimate with a
  confidence interval. Never call it a guarantee; never show the number without its interval or
  hide the noise assumption (see `docs/warranty.md`).
* Public datasets and clearly labelled synthetic data only. Protected attributes are excluded from
  model inputs and used only in audits.
* The ensemble that computes a warranty and the ensemble that evaluates it must be different
  models. Do not tune until results "look good" on test data.

### 5. Contracts first
Contracts live in `contracts/`, `src/credpath/common/models.py`, `src/credpath/common/config.py` and
`docs/bundle-format.md`. v0.1 is frozen at G0. A change needs a PR approved by the producer and
every consumer, a version bump and an entry in `contracts/CHANGELOG.md`. Prefer additive changes.
`recourse/` and `xai/` call models **only** through the `Predictor` interface (`predict_proba`
required, `contributions` optional).

### 6. Code quality
* Python 3.11+, type hints everywhere, `ruff` (lint + format), `mypy` strict on `src/`.
* Docstrings on public functions: what, inputs, outputs, errors.
* No wildcard imports. No global mutable state. `recourse/` and `xai/` are pure functions (inputs
  to outputs, no hidden I/O). Randomness is seeded and the seed is passed explicitly.
* Errors are typed exceptions with clear messages. No silent `except: pass`.
* TypeScript: strict, ESLint (jsx-a11y, i18next/no-literal-string), no `any` without a comment, API
  types generated from OpenAPI.

### 7. Testing [BLOCKER]
* Unit tests (pytest) for every public function; property tests (hypothesis) for recourse:
  immutable fields unchanged, bounds and direction respected, derived features consistent, returned
  paths really flip the decision, warranty in [0, 1], same input + seed gives identical output.
* Write tests alongside the code. Never make a test pass by editing the test unless you can explain
  why the test was wrong.
* A task is not done until a human other than the author ran the manual check and logged it as
  Pass in `docs/manual-test-log.md`.

### 8. Git and review
* Branches `feat/<area>-<short>`, `fix/...`, `docs/...`. Conventional Commits
  (`feat(recourse): add beam search`). Small PRs (about 300 lines), squash-merge, CI green.
* `main` is protected: no direct pushes, no force-push. A human reviews all AI-generated code.

### 9. Accessibility (UI work)
WCAG 2.2 AA, keyboard-only flows, visible focus, skip link, status never by color alone, charts have
a text/table alternative, strings in locales, layout works at 360 px and 200% zoom.

## Working agreement for agents

* Contract-first: you are given the contract file, the folder you may touch, and the tests that
  must pass. Stay inside that folder. Do not hardcode; read from config.
* One function or endpoint per task. Prefer pure functions. Keep diffs small and explainable.
* Verify before trusting: check package names, signatures and any statistic against docs or by
  running code. Do not invent APIs or dependencies.
* Do not add dependencies, services, accounts or network calls without asking.
* When unsure about a rule, ask the human; do not guess.

## Commands

`make setup` · `make lint` · `make test` · `make test-fast` · `make keys` · `make bench-latency` ·
`make bench-recourse` (synthetic until the real bundle exists) · `make verify` (lint + typecheck +
test; later also hardcoding + security). Other targets (`data`, `train`, `report`, `api`, `web`,
`demo`, `check-locales`) are added by their owners. If `make` is unavailable (Windows), run the
equivalent commands shown in the `Makefile`.
