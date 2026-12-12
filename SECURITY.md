# Security policy

CredPath is a hackathon decision-support prototype built on public and synthetic data. It is not
certified, and it must not be used for real lending decisions or with real personal data.

## Reporting a vulnerability

Please open a private security advisory on the GitHub repository (Security tab), or contact the
maintainers through the contact listed on the repository profile. Do not post exploit details in
public issues. We aim to acknowledge reports within a few days.

## Security design (summary)

Status as of 2026-12-11. The prototype is incomplete, so this separates what exists from what is
planned. Do not read the second list as protection that is already in place.

**Implemented and tested in this repository**

* No `eval`/`exec`: derived-feature formulas are checked against an allow-list and run in a
  `simpleeval` sandbox (`docs/adr/0001-safe-expressions.md`, hostile-formula tests).
* YAML (schemas, policy) is read with a safe loader: no Python tags, duplicate keys refused.
* The model-bundle manifest model rejects unsafe file paths (absolute paths, `..`, backslashes).
* Recourse output is rounded for display (`api_guard.output_decimals`) and never contains applicant
  values in error bodies in the reference endpoint; logs there hold hashes only.
* The reference endpoint validates input with Pydantic v2 (`extra="forbid"`, strict types, bounds
  from the schema) and a streaming body-size limit.
* `bandit` is run over `src/` during development (clean at the last run).

**Designed but not built yet (owner in brackets)**

* No pickle/joblib: models as LightGBM text or ONNX plus JSON, **verified by SHA-256 against
  `manifest.json` before loading** (Member 3's loader does not exist yet).
* Tamper-evident audit log (hash chain), authentication, per-key and per-IP rate limits and burst
  throttling against model extraction (Member 4).
* Secret scanning (gitleaks) in pre-commit and CI, `pip-audit`, pinned lockfile checks in CI
  (needs the repository and CI; versions are pinned in `constraints.txt` but `pip-audit` has not been run).
* A written threat model, `docs/threat-model.md`, **which does not exist yet** (owner: Member 4;
  each member adds their area).
