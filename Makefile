# CredPath Makefile. Targets here are the ones that exist at T0; owners add the rest:
#   data train report api web demo record-demo check-locales
# No `make` on Windows? Run the command shown under each target (inside the activated .venv).

PYTHON ?= python
VENV   ?= .venv
ifeq ($(OS),Windows_NT)
  VENV_BIN := $(VENV)/Scripts
else
  VENV_BIN := $(VENV)/bin
endif
RUN := $(VENV_BIN)/python -m

.PHONY: setup lint format typecheck test test-fast keys bench-latency bench-recourse bench-recourse-real verify

setup:  ## create the venv and install dev dependencies
	$(PYTHON) -m venv $(VENV)
	$(RUN) pip install --upgrade pip
	$(RUN) pip install -e ".[dev]"

lint:  ## ruff lint + format check          (python -m ruff check . && python -m ruff format --check .)
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format:  ## auto-fix lint and formatting
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

typecheck:  ## mypy strict on src/            (python -m mypy)
	$(RUN) mypy

test:  ## pytest + hypothesis                (python -m pytest)
	$(RUN) pytest

test-fast:  ## skip the slow statistical/property suites   (python -m pytest -m "not slow")
	$(RUN) pytest -m "not slow"

keys:  ## write contracts/emitted_keys.json   (python -m credpath.recourse.emitted_keys)
	$(RUN) credpath.recourse.emitted_keys

bench-latency:  ## recourse p50/p95 vs the policy budget (synthetic model until M3's bundle)  (python -m tests.support.dev_bench)
	$(RUN) tests.support.dev_bench

bench-recourse:  ## SYNTHETIC recourse comparison (CredPath vs naive vs DiCE); real numbers need M3's bundle  (python -m tests.support.dev_bench_recourse)
	$(RUN) tests.support.dev_bench_recourse

bench-recourse-real:  ## REAL recourse benchmark; needs M3's loader (stops with a clear message until it exists)
	@# Required: BUNDLE=<dir> APPLICANTS=<json> BOOTSTRAP=<n> SEED=<n> DICE_STEPS=<n>. Set
	@# DISJOINT_VERIFIED=yes ONLY after verifying the evaluation ensemble shares no model with the
	@# warranty ensemble; it is an attestation, never a default. Output carries the label REAL.
	$(if $(BUNDLE),,$(error set BUNDLE=<bundle dir>))
	$(RUN) credpath.recourse.benchmark --bundle $(BUNDLE) --label REAL --applicants-json $(APPLICANTS) 		--bootstrap $(BOOTSTRAP) --seed $(SEED) --dice-limit-steps $(DICE_STEPS) 		$(if $(filter yes,$(DISJOINT_VERIFIED)),--ensembles-disjoint,)

# `verify` grows to include the hardcoding checker and security scans when M4 delivers them.
verify: lint typecheck test
