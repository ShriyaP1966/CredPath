# CredPath: Common Team Rules (v1.0)

Markdown transcription of "CredPath: Common Team Rules (v1.0)" (Part 2 of the shared PDF,
`CredPath_Shared_Overview_Rules_GPU.pdf`), plus the RTX addendum items that change contracts. If this
file and the PDF differ, the PDF is authoritative; fix this file. Rules marked **[BLOCKER]** mean
the PR is not merged until fixed. Free-tier facts were last verified 9 Dec 2026; re-check any
service before depending on it.

## 0. What we are building

CredPath is an explainable credit-decision layer for lenders. For every automated decision it
(1) explains why, (2) gives a rejected applicant a feasible path to approval with a Recourse
Warranty (how likely that path still works after the model is retrained or the inputs are slightly
off), and (3) sends decisions with unstable reasoning to a human instead of auto-rejecting them.

**Problem statement (use this wording everywhere):** Automated credit decisions are opaque.
Rejected applicants get no reason and no path forward, lenders cannot tell which automated
rejections to trust, and the "what to change" advice from existing tools often stops being true as
soon as the model is retrained.

Who it is for: NBFCs and digital lenders (buyers), credit-risk and compliance teams (daily users),
applicants (beneficiaries). What it is not: a certified compliance product, a real lending system,
or something trained on real people's data. It is a decision-support prototype built on public and
synthetic data.

## 1. The 12 non-negotiables

1. No hardcoding (section 2). **[BLOCKER]**
2. No fake results. Every number on screen, in the README or in slides comes from code you can
   re-run. **[BLOCKER]**
3. ₹0 and no card. Nothing that asks for a credit/debit card, UPI mandate, or "free trial that
   converts to paid" (section 4). **[BLOCKER]**
4. Contracts first. Interfaces are agreed and frozen before anyone builds against them (section 10).
5. Every PR is tested twice: automated tests and a manual check logged in
   `docs/manual-test-log.md` (section 7). **[BLOCKER]**
6. Security basics are not optional (section 5). **[BLOCKER]**
7. Accessibility is a feature, not a polish item (section 8).
8. Reproducible: a clean checkout runs with
   `make setup && make data && make train && make test && make demo`.
9. A human reviews all AI-generated code before merge. "The agent wrote it" is never a defence.
10. Honest claims only. Say "supports audit-readiness", never "compliant" or "certified". Report
    negative benchmark results too.
11. Small PRs, main always green. No direct pushes to main.
12. Deploy early. A deployed walking skeleton by B+8 beats a perfect model nobody can open.

## 2. No-hardcoding rules

"Hardcoding" means a value that should be configurable, derived, or generated is typed directly
into code. If a value in the left column is typed in code, the PR is rejected.

| What | Must live in | Violation example |
|---|---|---|
| Approval threshold, margins, min warranty, ensemble size, LIME samples/seeds, review budget | `configs/policy.yaml` | `if p > 0.5:` |
| Feature names, types, bounds, step sizes, mutability, direction, cost weights, lead times, protected flags | `configs/schemas/<dataset>.schema.yaml` | `["LIMIT_BAL", "AGE"]` in Python or TSX |
| Dataset source, target column, split ratios, seed | `configs/datasets/<dataset>.yaml` | `pd.read_csv("C:/Users/...")` |
| URLs, ports, origins, hostnames | environment variables (`.env`, loaded by `configs/app.yaml`) | `"http://localhost:8000"` in fetch calls |
| Secrets (API keys, signing keys) | `.env` locally, platform secret store when deployed | any key string in git history |
| User-facing text (every language) | `apps/web/src/locales/*.json` | `<h1>Your result</h1>` |
| Colors, spacing, fonts, radii | design tokens (`tokens.css` / Tailwind theme) | `#1a1a2e` inside a component |
| Model version, bundle hash, config hash | generated at train time into `manifest.json` | `"v1.0"` typed in the API |
| Metrics, charts, numbers in README/slides | generated into `reports/metrics.json` by `make report` | `"94% accuracy"` typed by hand |
| Demo applicants | sampled by script from the test split with a seed | a hand-written JSON "perfect demo applicant" |
| Form fields in the UI | built at runtime from `GET /v1/schema` | a hand-built `<input name="age">` |
| Reason codes and explanation text | structured keys + numbers from the API, text from locale files | f-strings with feature names in Python |

**Fake-data and mock rules.** Mocks (MSW in the web app, stubs in Python) are allowed only in tests
and in dev mode, never in a production build. CI greps the built bundle and fails if `msw` or
`mock` is present. **[BLOCKER]** "Offline demo mode" is allowed only as a replay of real recorded
outputs produced by `make record-demo`, and the UI must show a visible "Recorded real output"
badge. A cached result must carry the model version, bundle hash and timestamp it came from.

**Allowed constants:** mathematical constants, HTTP status codes, loop bounds, tolerances inside
tests. If a magic number remains, make it a named constant with a one-line comment saying why.

**Enforcement.** (1) `scripts/check_no_hardcoding.py` runs in CI and pre-commit (owner: Member 4).
It flags URLs/ports outside config, key-like strings, hex colors outside tokens, feature-name
literals from the schema found in `src/` or `apps/web/src/`, and threshold-like literals next to
words like threshold, margin, alpha. (2) ESLint `i18next/no-literal-string` fails the web build on
raw UI strings. (3) Swap tests before each gate: edit a value in `configs/policy.yaml` and
behaviour changes with no code edit; switch to the second dataset's config and pipeline, API and
UI run end-to-end with no code edit; edit one string in `locales/en.json` and the UI changes with
no code edit. (4) Reviewer checklist item on every PR: "I searched the diff for literals."

## 3. Data and honesty rules

* **Data:** public datasets (UCI) and clearly labelled synthetic data only. Never real customer
  data. Show a persistent "Public/synthetic data, demonstration only" notice in the UI.
* **Fairness:** protected attributes (`role: protected` in the schema) are excluded from model
  inputs and used only in audits. Say honestly that excluding them does not guarantee fairness.
* **Claims:** never say "bank-grade", "compliant", "certified", "RBI-approved", or quote
  market-size numbers you cannot source. Regulatory text may be referenced as context ("aligned
  with the principles of...").
* **Benchmarks:** train/validation/test splits are fixed by seed. The ensemble used to compute a
  warranty and the ensemble used to evaluate it must be different models.
* **Negative results** go into the report, with the trade-off explained.
* **Research credit:** the Recourse Warranty builds on published robust-recourse work. Our
  contribution is a productized, schema-driven, auditable implementation, not a new theorem.

## 4. Zero-cost rules (no money, no cards)

* If any signup, upgrade, "start trial" or quota-increase screen asks for a card, stop and pick
  another service. Do not add a card "just for verification". Do not use anyone's family card.
* One person, one account. No sharing of paid-account logins.
* Approved free services: GitHub (public repo) + Actions; Cloudflare Pages
  (frontend); your own laptop + Cloudflare Quick Tunnel (live demo backend; Render free as
  fallback: no card, 512 MB RAM, sleeps after 15 idle minutes, filesystem wiped on redeploy);
  SQLite file; UCI datasets (check licenses); OBS Studio; Claude (Member 1's own plan) and
  Antigravity (free Individual tier for others); optional Google AI Studio Gemini free tier (send
  only synthetic/public data, off by default); optional local Ollama.
* Do not use: Hugging Face Docker/Gradio Spaces for the backend (paid), Gemini CLI free sign-in
  (reported discontinued 18 Jun 2026).
* Free API and agent quotas are per person. Do not paste teammates' keys into chats. Never put keys
  in prompts, screenshots, issues or commits.

## 5. Security rules **[BLOCKER]**

1. **Secrets:** never in git. `.env` is git-ignored; `.env.example` lists variable names only.
   gitleaks runs in pre-commit and CI. If a key leaks: rotate it first, then clean history.
2. **No pickle/joblib** for anything we did not just train ourselves. Models are LightGBM text
   files plus JSON (calibration, preprocessing). Bundles are verified by SHA-256 against
   `manifest.json` before loading. "Bring your own model" never accepts pickles.
3. **No eval/exec.** Derived-feature formulas are evaluated with `simpleeval`, no attribute access,
   no function calls beyond a small allowed list. Test with a malicious formula.
4. **Validate every input** with Pydantic v2 (`extra="forbid"`, numeric bounds from the schema,
   string length limits, body-size limit).
5. **Auth:** lender-console endpoints need an API key (stored hashed, compared in constant time).
   Applicant report links use short-lived signed tokens. No auth is never the default in a
   deployed build.
6. **Rate limits and extraction guard:** per-key and per-IP limits on decision and recourse
   endpoints. Responses are rounded to a configured precision and bursts are throttled.
7. **CORS:** allow-list from env, never `*` in deployed builds. Set security headers (CSP,
   X-Content-Type-Options, Referrer-Policy, Permissions-Policy).
8. **Logs:** structured, no secrets, no raw applicant records. Use IDs and hashes.
9. **Dependencies:** pin exact versions in lockfiles, run pip-audit and npm audit in CI, review new
   dependencies (license + maintenance) before adding.
10. **Privacy by design (DPDP-minded):** collect nothing real, minimize fields, keep purpose
    limitation in the model card. Engineering hygiene, not legal advice.
11. **Threat model:** `docs/threat-model.md` lists assets, attackers, abuses (extraction, gaming
    recourse, tampering with the audit log, prompt injection into the optional LLM) and the
    mitigation for each. Owner: Member 4; everyone adds the threats in their own area.
12. **LLM safety:** the optional LLM only rewrites wording. It never receives raw data beyond the
    structured explanation JSON and never invents numbers: a number guard rejects any output
    containing a number not present in the JSON and falls back to the template.

## 6. Code quality rules

* **Python:** 3.11+, type hints everywhere, ruff (lint + format), mypy on `src/`, docstrings on
  public functions (what, inputs, outputs, errors), no wildcard imports, no global mutable state,
  pure functions in `recourse/` and `xai/` (inputs to outputs, no hidden I/O), seeded randomness
  passed explicitly, errors as typed exceptions with clear messages.
* **TypeScript:** strict mode, ESLint (+ jsx-a11y, i18next/no-literal-string), Prettier, no `any`
  without a comment, API types generated from OpenAPI (never hand-written), components small and
  tested.
* **Structure:** follow the repo layout. One owner per folder (see CODEOWNERS). Do not edit another
  member's folder without a PR they approve.
* **Git:** branches `feat/<area>-<short>`, `fix/...`, `docs/...`, short-lived (under ~4 hours).
  Conventional Commits (`feat(recourse): add beam search`). Commit as yourself. PRs of at most
  ~300 changed lines where possible, using the PR template, one reviewer who is not the author.
  Squash-merge. CI must be green. `main` is protected: no force-push, no direct pushes.
* **Review checklist (reviewer ticks all):** tests present and meaningful; no literals that belong
  in config; errors handled; no secrets; input validated; UI strings in locales; accessibility
  checked (if UI); manual test logged; docs updated; contracts unchanged or version-bumped.

## 7. Testing rules

* **Pyramid:** unit tests (pytest) for every public function. Property tests (hypothesis) for
  recourse: never changes immutable fields; stays within bounds and direction; derived features
  stay consistent; returned paths really flip the decision on the main model; warranty is in
  [0, 1]; same input + seed gives identical output.
* **Contract tests:** schemathesis fuzzes the API against `contracts/openapi.json`.
* **Web:** Vitest + Testing Library for components, Playwright for end-to-end,
  `@axe-core/playwright` inside the e2e tests.
* **Performance:** a script measures p50/p95 latency and peak memory (`make bench-latency`).
* **Security:** bandit, pip-audit, npm audit, gitleaks.
* **Coverage targets** (not goals in themselves): `recourse/` and `xai/` >= 85% lines, `api/` >= 80%,
  web critical flows covered by e2e. A meaningful test beats a coverage number.
* **Manual testing (mandatory):** every feature is checked by hand by someone other than the author
  using the step lists in each member's plan. Record each check in `docs/manual-test-log.md`:
  `| Date/time | Feature | Tester | Steps run (ID) | Expected | Actual | Pass/Fail | Notes/Bug link |`.
  A task is not done until its manual log row says Pass.
* **Gate regression:** before each gate (G1, G2, G3) run the full manual checklist of every member
  from a clean clone on a second machine (or a fresh directory).

## 8. Accessibility, inclusion and UX rules

Target WCAG 2.2 AA. Keyboard-only use works for every flow, with a visible focus ring and a skip
link. Every color pair passes contrast (4.5:1 text, 3:1 UI). Status is never conveyed by color alone
(icon + text + color). Charts have a text/table alternative. Async progress uses `aria-live`. Forms
have labels, helper text and an error summary. Respect `prefers-reduced-motion`. Layout works at
360 px width and at 200% zoom without horizontal scrolling. English baseline, Hindi second, Odia a
stretch; set the `lang` attribute per locale; self-host fonts (Devanagari and Odia coverage);
machine-translated strings are marked "draft" until a fluent person reviews them. Plain language at
roughly Class 8 reading level; no jargon like "SHAP value" in the applicant view. Never blame the
applicant: say what changed and what could help.

## 9. Performance and efficiency budgets (targets to measure, not promises)

| Item | Target |
|---|---|
| Fast path (validate + predict + native TreeSHAP) | p95 < 300 ms on a laptop |
| Full verified recourse (search + warranty) | p95 < 8 s on a laptop, async with visible progress |
| LIME (multiple seeds) | async, < 6 s |
| API memory | < 450 MB RSS (fits a 512 MB free host); otherwise laptop + tunnel mode |
| Web LCP | < 2.5 s on Lighthouse mobile preset |
| Web initial JS | < 200 KB gzip |
| Lighthouse accessibility | >= 95; axe: 0 serious/critical |

Efficiency habits: batch predictions (vectorized), cache SHAP/LIME/warranty results by (input hash +
bundle hash + config hash), never recompute on every keystroke, debounce what-if sliders.

## 10. Contracts and handoffs

Contracts live in `contracts/`: `feature_schema.json` (JSON Schema for the schema YAMLs),
`openapi.json` (generated from FastAPI and committed), Pydantic models in
`src/credpath/common/models.py`, and the model bundle format (`docs/bundle-format.md`).

**Freeze:** v0.1 is frozen at G0 (B+2). Changes need a PR approved by both the producer and every
consumer, a version bump and an entry in `contracts/CHANGELOG.md`. Additive changes preferred.

**Bundle format** (`artifacts/<dataset>/<version>/`): `model.txt` (LightGBM), `ensemble/*.txt`,
`calibration.json`, `reliability_meta.json`, `schema.yaml` (copy), `policy.yaml` (copy),
`background.parquet` (sample for explanations), `manifest.json` (file to SHA-256, library versions,
seeds, data hash, git commit). Addendum: `model_type: lightgbm | onnx`.

A handoff is complete only when (a) the artifact is merged to main or attached as agreed, (b) the
receiver ran the acceptance check from the handoff table and confirmed in the team chat, and (c) a
one-paragraph handoff note exists. **Blocked?** If you wait more than 30 minutes for a handoff, say
so in the team chat. The lead decides whether to unblock with a temporary fixture (tests/dev only)
or re-order work.

## 11. Working with AI coding agents

`AGENTS.md` sits at the repo root and its contents are also pasted into each tool's
rules/custom-instructions area. Agents follow these rules as written. Contract-first prompting:
give the agent the schema/contract file, the folder it may touch, the tests that must pass, and
"do not hardcode; read from config". One function or endpoint per prompt; tests alongside. You are
the reviewer: read every diff, run the tests yourself, check for hardcoded values, invented
APIs/package names and silent `try/except: pass`. Never ask an agent to "make the tests pass" by
editing the tests without a reason you understand. Verify package names, signatures and statistics
against docs or by running code. No secrets, keys or real data in prompts. Free-tier members: keep
context short, batch questions, stop agent loops that spin, and save heavy use for integration days.

## 12. Rhythm, gates and the scope-cut ladder

Time unit: B+h is h hours after the build starts. Stand-ups at B+0 and every 4 waking hours (10
minutes: done / next / blocked), written in the team chat.

* **G0 (B+2):** repo scaffold, contracts v0.1 frozen, CI green on an empty test.
* **G1 (B+8):** walking skeleton: one applicant goes UI to API to real model to SHAP to one recourse
  path to UI, deployed or runnable with one command.
* **G2 (B+20):** feature freeze: Recourse Warranty, Reliability Gate, audit log, lender console,
  applicant report all working end-to-end.
* **G3 (B+30):** release candidate: deployed, benchmarks generated from a clean checkout, docs
  complete, demo rehearsed twice.
* **Submit by B+34.** The last 2 hours are buffer, never feature time.

Scope-cut ladder (cut from the top when behind): Odia language, then local LLM button, then the
model-agnostic stretch, then extra console polish, then optional LLM wording, then second dataset in
the UI (keep it in the pipeline), then fairness panel visuals (keep the numbers), then Evidence page
charts (keep the JSON). Never cut: Recourse Warranty, Reliability Gate, tests, manual test log,
README, deployment/offline demo, accessibility basics.

## 13. Global definition of done (any task)

1. Code merged to main via reviewed PR, CI green.
2. Automated tests added and passing.
3. Manual check from your plan executed by a different person, logged as Pass.
4. No hardcoding findings; no secrets; no new dependency without review.
5. Contracts unchanged or version-bumped with consumer sign-off.
6. Docs updated (README section, docstrings, or ADR).
7. The artifact you promised to the next person is delivered and acknowledged.

## 14. Submission checklist

Every member registered individually on the hackathon platform. Organisers' rules on pre-built work
and judging criteria read and confirmed in writing (screenshot saved). Public GitHub repo, MIT
license, clean history, no secrets, README with architecture diagram, screenshots and one-command
run. Live URL(s) tested from a phone on mobile data, plus recorded-demo fallback and a 2-minute
demo video. Pitch deck generated from `reports/metrics.json` numbers. `docs/model-card.md`,
`docs/dataset-card.md`, `docs/threat-model.md`, `docs/manual-test-log.md` present. Judge Q&A cheat
sheet rehearsed by all four. Submission made by B+34, confirmation screenshot saved.

## 15. Templates

Pull request template: `.github/pull_request_template.md`.

Handoff note:

```
From: <name/role>  To: <name/role>  Time: B+<h>
Artifact: <path or link>   Version/hash: <sha or tag>
What it is: <2 lines>
How to use it: <command or code snippet>
Acceptance check I ran: <what, result>
Known limits / TODO: <list>
```

## Addendum: RTX laptops (contract-relevant parts)

* `Predictor` interface in `common/models.py` (additive, G0): `predict_proba(X)` required,
  `contributions(X)` optional (if missing, fall back to a model-agnostic explainer). `recourse/` and
  `xai/` call only this interface.
* Bundle format gains `model_type: lightgbm | onnx`; a neural network is exported as ONNX (inference
  with onnxruntime on CPU). No pickle, no raw `torch.load` of untrusted files.
* Golden examples by B+4 (Member 1): one backend endpoint, one ML/XAI function, one schema-driven
  web form field with test and i18n keys. Teammates are told: "follow the pattern in this file."
* The GPU is not needed for the core product (tabular models). Never make the hosted fallback
  depend on an LLM or a GPU.

## Team addition (2026-12-10): wording of the Recourse Warranty

Not part of the PDF. Describe the warranty as **robustness under an assumed noise model** (an
estimate with a confidence interval). Never "guarantee". Details and the noise model:
`docs/warranty.md`.

