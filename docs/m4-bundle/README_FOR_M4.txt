CredPath: M1 -> M4 integration bundle (credpath-m4-integration.zip)
===================================================================
From: Member 1 (recourse engine).  For: Member 4 (API).
Everything here is SYNTHETIC (a small analytic test model and made-up applicants). No real data,
no secrets, nothing is a result to quote.

WHAT IS IN THE ZIP
  docs/api-integration.md                 the call surface, request/response examples, error mapping
  tests/contract/recourse_contract.py     THE REUSABLE CHECKS: point them at your API (section B)
  tests/contract/test_recourse_contract_golden.py   runs those checks on OUR reference endpoint and
                                          proves they catch 10 injected defects (section A)
  src/credpath/common/, src/credpath/recourse/   the engine code the tests import (you did not have
                                          these; they are M1's folders at the version of this zip)
  tests/support/, docs/golden-examples/backend/, configs/policy.yaml, contracts/feature_schema.json,
  tests/fixtures/sample.schema.yaml       only what section A needs to build the reference endpoint
  requirements-m4.txt, pytest.ini         exact package versions; pytest settings for section A

NOTE ON docs/api-integration.md: the copy inside a zip is a snapshot. If M1 sent you a newer
standalone copy of that page, the standalone copy wins; where they differ it is the newer one
(for example it explains why the decision and recourse examples show different provenance hashes).

PYTHON AND PACKAGES (exact versions, verified in a fresh virtual environment on Python 3.13;
Python 3.11 or newer is required)
  numpy==2.5.5  pandas==3.1.2  pydantic==2.14.4  PyYAML==6.0.4  simpleeval==1.0.8
  jsonschema==4.26.0  lightgbm==4.7.0  scipy==1.18.1  fastapi==0.166.0  httpx==0.29.0  pytest==9.2.0
Section A needs all of them (lightgbm and scipy only for the reference endpoint's test model).
Section B needs only: numpy, pandas, pydantic, PyYAML, simpleeval, jsonschema, fastapi, httpx,
pytest (you already have the API ones).

A. RUN THE SHIPPED TESTS (proves the checks work; does NOT test your API)
  1. Extract the zip into a NEW EMPTY folder. Do not extract it into your repo: it contains
     src/credpath/__init__.py and tests/__init__.py and would overwrite yours.
  2. Create and activate a virtual environment, then install the packages:
       Windows (PowerShell or cmd):   python -m venv venv
                                      venv\Scripts\activate
                                      pip install -r requirements-m4.txt
       macOS / Linux:                 python -m venv venv
                                      source venv/bin/activate
                                      pip install -r requirements-m4.txt
     (You can also skip activating and call venv\Scripts\python -m pip ... and
     venv\Scripts\python -m pytest ... directly.)
  3. python -m pytest tests/contract
  Expected: "12 passed" in about 5 to 60 seconds, plus one StarletteDeprecationWarning about httpx
  (harmless, from the installed fastapi/starlette versions). Run it from the folder root.

B. POINT THE CHECKS AT YOUR API (this is the part you need)
  1. Copy tests/contract/recourse_contract.py (and an empty tests/contract/__init__.py if you have
     none) into your repo's tests folder.
  2. It imports credpath.common.models and credpath.recourse.keys. If your repo does not have them
     yet, copy src/credpath/common/ and src/credpath/recourse/__init__.py + keys.py (the checks
     need nothing else from recourse/). Do not overwrite a src/credpath/__init__.py you already have.
  3. In a test of yours:
         from fastapi.testclient import TestClient
         from tests.contract.recourse_contract import assert_recourse_contract
         assert_recourse_contract(
             TestClient(app),
             rejected=<JSON body of an applicant your model rejects>,
             approved=<JSON body of an applicant your model approves>,
             decimals=<policy.api_guard.output_decimals>,
             body_limit=<your request body limit in bytes>,
             max_paths=<policy.recourse.max_paths>,
         )
     (run_recourse_contract(...) returns the problem list instead of raising.)
  4. POST /v1/recourse is not wired yet, so the first run will list problems. That is expected:
     the list is your to-do list. It checks status codes, error bodies ({"errors":[{key,params}]}
     with no prose and no echoed applicant values), registered message keys with exactly their
     parameters, rounding to the policy precision, a warranty on every path, identical answers on
     repeat, /v1/decisions attaching the cached recourse, and the OpenAPI entry. Details:
     docs/api-integration.md, section "Contract checks Member 4 can run against their API".

Questions go to M1. Wording rule for anything shown to users: the warranty is "robustness under an
assumed noise model", never a guarantee.
