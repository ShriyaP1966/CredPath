# CredPath

**Every decision explained. Every rejection a path forward.**

CredPath is an explainable credit-decision layer that sits next to a lender's own model. For each
automated decision it (1) explains why, (2) gives a rejected applicant **feasible, realistic paths to
approval**, each with a **Recourse Warranty** (how robust the path is to model retraining and
measurement noise), and (3) sends decisions with unstable reasoning to a human instead of
auto-rejecting them.

> **Prototype.** Built for a hackathon on public/synthetic data. It is a decision-support prototype,
> not a certified or compliance product, and not trained on anyone's real financial data. It
> supports audit-readiness; it is not "compliant" with anything.

## Contents
[Status](#status) · [Quick start](#quick-start) · [Python version](#python-version-and-environment) ·
[The Recourse Warranty](#the-recourse-warranty-what-it-means-and-what-it-does-not) ·
[How it works](#how-it-works) · [Layout](#repository-layout) · [Limitations](#honest-limitations) ·
[AI assistance](#ai-assistance-and-review) · [Documentation](#documentation) ·
[Contributing](#contributing-and-rules) · [License](#license)

## Status

| Part | State |
|---|---|
| Contracts, schema loader, safe expressions, policy | built and tested |
| Recourse engine, Warranty, service layer, benchmark machinery | built; tested on a **synthetic** model, and smoke-tested on M3's real v0 bundle (it loads and verifies, and recourse runs); no real evaluation yet |
| Model training, bundle build, calibration, ensembles (`ml/`) | delivered by M3 (bundle v0 verifies); not yet independently reviewed by the lead; some mypy and ruff issues remain in M3's files |
| Explanations (SHAP/LIME), reliability gate, fairness | **TODO(M3)**: not in this repository yet |
| API, auth, audit log, deployment | **TODO(M4)** |
| Web app (applicant report, lender console), translations | **TODO(M2)** |
| Benchmarks on real data (validity after a model update vs DiCE and a naive baseline) | **TODO(M3 + M1):** no real results exist yet; it needs M3's v1 evaluation ensemble, because v0's is empty |

**No number in this README is a measured result.** Real numbers will be generated into
`reports/metrics.json` by `make report` and quoted from there. TODO(M3): replace this paragraph with
the generated table once it exists.

## Quick start

Needs Python 3.11 or newer and a virtual environment (see below). `make` is optional; each target's
plain command is in the `Makefile`. **Run every command from the repository root** (the dev tools are
modules of the `tests` package). The first `pip install` downloads several hundred megabytes and
can take many minutes on a slow connection.

```bash
python -m venv .venv                 # or: uv venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev,ml]"           # add ",bench" for the DiCE baseline

python -m pytest -m "not slow"       # fast suite (make test-fast)
python -m pytest                     # everything (make test); several minutes. Without `bench`,
                                     # the two live-DiCE tests are skipped (that is expected)
python -m ruff check . && python -m mypy      # lint and types (make verify runs all three)
```

What you can run today (all on the **synthetic** test model; real runs wait for the real bundle):

```bash
python -m tests.support.dev_demo --nth 2 --robust    # recourse paths with warranty for one applicant
python -m tests.support.dev_bench                    # recourse latency vs the policy budget (make bench-latency)
python -m tests.support.dev_bench_recourse           # SYNTHETIC method comparison + labelled report (make bench-recourse)
python -m tests.support.dev_inspect --applicants 5   # check paths against every rule (add --schema second)
python -m tests.support.dev_apply --nth 0            # apply a path by hand and score it before/after
python -m credpath.common.schema_loader configs/schemas/<file>.schema.yaml    # validate a schema
python -m credpath.recourse.emitted_keys             # regenerate contracts/emitted_keys.json (make keys)
```

One-command demo (`make demo`, UI -> API -> model -> explanation -> recourse): **TODO(M4/M3):** not
available until the API and the model bundle exist.

## Python version and environment

* **Requires Python 3.11 or newer** (`requires-python = ">=3.11"` in `pyproject.toml`).
* **Tested on 3.11 and 3.13.** On 3.13 the full suite (lint, mypy, tests) runs in development. On
  3.11 a teammate verified that the contracts (`credpath.common`) import and work; the full suite
  has not yet been run on 3.11 (**TODO:** run it in CI on both versions).
* **Always use a virtual environment**, never the system Python (`python -m venv .venv`, or `uv venv`
  then `uv pip install -e ".[dev]"`; the `venv` commands are the ones we ran, the `uv` equivalents are
  standard but not yet run by us).
* Extras: `dev` (tests, lint, types), `ml` (LightGBM, scikit-learn, pyarrow), `api`, `bench`
  (DiCE). Exact versions used in development are in `constraints.txt`.
  *Note:* a clean `pip install -e ".[bench]"` also installs `xgboost` (a declared dependency of
  `dice-ml`). In the development environment the large `xgboost` download failed, so `dice-ml` was
  installed without it; DiCE's scikit-learn backend, which is all we use, ran fine (verified by running
  its tests), but `pip check` there reports it missing.

## The Recourse Warranty (what it means, and what it does not)

Every recourse path carries an estimated **robustness under an assumed noise model**: the share of
retrained models, and of noisy copies of the applicant's inputs, for which that exact path is still
approved, with a confidence interval. The noise model is an explicit assumption: Gaussian,
independent per feature, standard deviation taken from the schema (`absolute`: the declared value;
`relative`: the declared fraction **of the applicant's own value**, not of the feature's range).

* It is an **estimate, not a guarantee**. Never describe it as one, and never show the number
  without its interval or hide the noise assumption (`docs/warranty.md`, `AGENTS.md`).
* The retrained models are a proxy ensemble (bootstrap resamples with small hyperparameter jitter),
  not the lender's actual next model.
* Benchmarks use a **separate** evaluation ensemble, never the one that produced the warranty.

Definition, worked example and limits: [docs/warranty.md](docs/warranty.md); decision record:
[ADR 0003](docs/adr/0003-warranty-definition.md).

## How it works

```
applicant -> validate (schema-built) -> derive features -> model (Predictor) -> decision
                                                                   |
                      rejected? -> RecourseService: candidates from the schema -> beam search
                                   -> plausibility (real-data range + kNN) -> warranty (K models + N noisy
                                   copies) -> drop dominated paths -> widen margin if needed -> result
```

Nothing is hardcoded: thresholds and budgets live in `configs/policy.yaml`, feature rules in a schema
YAML, user-facing text in locale files (the backend emits translation keys plus numbers only).
Architecture, owners and status per component: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Repository layout

```
contracts/    frozen shapes everyone builds against: JSON Schema, API draft, key list, changelog
configs/      policy.yaml (all thresholds), schemas/ (per-dataset feature rules)
src/credpath/
  common/     models (contracts), config, schema loader, safe expressions, hashing
  recourse/   candidates, search, plausibility, warranty, robust search, service, baselines, evaluation
  ml/         delivered by M3 (training, calibration, ensembles, bundle build and loader)
  xai/        TODO(M3): not in this repository yet
  api/        TODO(M4): not in this repository yet
apps/web/     TODO(M2)
docs/         architecture, ADRs, warranty, bundle format, API integration, rules, logs, golden examples
tests/        unit, property, contract; tests/support is dev-only (synthetic model and benches)
```

## Honest limitations

* **The benchmark numbers are synthetic.** The synthetic model once scored an applicant 0.99 when
  the true risk was 0.09 (a bug in the test generator, since fixed); it shows why results on a made-up
  model prove the machinery, not the idea. No claim is made that CredPath beats DiCE or any other
  method; the benchmark code exists and its output is labelled SYNTHETIC until real data is used.
* **The real-bundle checks are smoke tests, not an evaluation.** They ran on the public UCI Taiwan
  credit-card default dataset (the bundle's background sample, not a test split): of 20 rejected
  real rows, 7 got a feasible path, 12 got `no_feasible_path` and 1 got `low_warranty`, and recourse
  latency and memory were measured on the real bundle. They show the machinery works on real data;
  there is no real benchmark yet.
* The warranty rests on an **assumed noise model** and a **proxy ensemble**; its interval covers
  sampling uncertainty only. Against step-like models it plateaus as noise grows.
* Diversity of the returned paths is modest when one feature dominates the model.
* It explains the lender's own model; it does not make that model fair. Protected attributes are kept
  out of model inputs and used only in audits, which measures disparities but does not remove them.
* Public and synthetic data only; no real customer data. Regulatory fit needs legal review.
* By design, models are LightGBM text or ONNX plus JSON, verified by checksum, with no pickle path.
  Nothing loads real models yet: the verifying loader is **TODO(M3)**. See `SECURITY.md` for what is
  implemented today and what is only planned.

## AI assistance and review

Most of the code and documents in this repository were written by an AI coding assistant (Claude Code)
working for the team lead, who directs the work, makes the design decisions and runs the manual
checks. A human reviews every diff before merge. A line-by-line human review of the existing code is
in progress and not yet complete; [docs/REVIEW_GUIDE.md](docs/REVIEW_GUIDE.md) shows where it stands.

## Documentation

| Topic | File |
|---|---|
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Decisions | [docs/adr/](docs/adr/README.md), [docs/decisions-log.md](docs/decisions-log.md) |
| Recourse Warranty | [docs/warranty.md](docs/warranty.md) |
| Policy keys, bundle format, API | [docs/policy-keys.md](docs/policy-keys.md), [docs/bundle-format.md](docs/bundle-format.md), [contracts/api-draft.md](contracts/api-draft.md), [docs/api-integration.md](docs/api-integration.md) |
| Contract history | [contracts/CHANGELOG.md](contracts/CHANGELOG.md) |
| Team rules | [AGENTS.md](AGENTS.md), [docs/COMMON_RULES.md](docs/COMMON_RULES.md) |
| Examples to copy | [docs/golden-examples/](docs/golden-examples/README.md) |
| Manual test log, deliberate-bug checks | [docs/manual-test-log.md](docs/manual-test-log.md), [docs/MUTATION_CHECKS.md](docs/MUTATION_CHECKS.md) |
| Reviewing the code (lead's guide, rota) | [docs/REVIEW_GUIDE.md](docs/REVIEW_GUIDE.md), [docs/REVIEW_ROTA.md](docs/REVIEW_ROTA.md) |
| Judge Q&A (honest answers, evidence pointers) | [docs/JUDGE_QA.md](docs/JUDGE_QA.md) |
| Benchmark report templates | [docs/templates/](docs/templates/recourse_result_paragraph.md) |

## Contributing and rules

Read `AGENTS.md` first (it also applies to AI coding agents). In short: no hardcoded values, no
`eval`/pickle, tests alongside code, a human reviews every AI-generated diff, a manual check by
someone other than the author before a task counts as done, honest claims only, and everything must
work at zero cost. Security reports: [SECURITY.md](SECURITY.md).

## License

MIT, see [LICENSE](LICENSE).
