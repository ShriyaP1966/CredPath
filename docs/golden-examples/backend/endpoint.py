"""GOLDEN EXAMPLE (for Member 4): one complete, schema-driven endpoint. Follow this pattern.

``POST /v1/decisions`` takes an applicant, scores it through the ``Predictor`` interface and
returns a ``DecisionResponse``. What this file demonstrates, and what to copy:

* **Everything configurable is injected**: policy (``PolicyConfig``), schema, predictor, model
  version, bundle hash, body-size limit and clock arrive as arguments of ``create_app``. No
  globals, no literals for thresholds, ports, feature names or versions.
* **Input validation is built from the schema at runtime**: field names, types, bounds and
  categories come from ``configs/schemas/<dataset>.schema.yaml``. Strict types, ``extra="forbid"``.
* **Body-size limit** enforced while streaming, before parsing.
* **Errors are keys + params** (``KeyedMessage``), never prose, and never echo applicant values.
* **No raw applicant data in logs**: only the input hash.
* **Extraction guard**: outputs are rounded to ``policy.api_guard.output_decimals``.
* **OpenAPI** documents the runtime-built request body and the error responses.

* **Derived features** are recomputed from the applicant's inputs with
  ``FeatureSchema.compute_derived`` before scoring; the model sees exactly the schema's
  ``model_features`` (never protected, id or excluded columns).

* **Recourse (task T3)**: with a ``RecourseService`` the app also serves ``POST /v1/recourse``
  (CPU-bound work runs in a worker thread, results are cached and rounded by the service, typed
  errors become keyed responses) and ``POST /v1/decisions`` attaches recourse **only when it is
  already cached**, so the fast path never waits for a search.

Limits of this example (to be handled by the real implementation): auth, rate limits, true async
progress (SSE) for the slow path and the audit chain are Member 4's to add.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from starlette.concurrency import run_in_threadpool

from credpath.common.config import PolicyConfig, policy_hash
from credpath.common.errors import (
    ApplicantNotRejectedError,
    FormulaEvaluationError,
    PredictorOutputError,
    RecourseInputError,
)
from credpath.common.hashing import canonical_hash
from credpath.common.models import (
    Decision,
    DecisionLabel,
    DecisionResponse,
    KeyedMessage,
    Predictor,
    Provenance,
    RecourseResult,
    checked_predict_proba,
)
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.recourse.service import RecourseService

logger = logging.getLogger(__name__)

# HTTP status codes are allowed constants (rules: "Allowed constants").
_BAD_REQUEST = 400
_PAYLOAD_TOO_LARGE = 413
_UNPROCESSABLE = 422
_CONFLICT = 409
_SERVER_ERROR = 500


def _utc_now() -> datetime:
    return datetime.now(UTC)


def build_applicant_model(schema: FeatureSchema) -> type[BaseModel]:
    """Build the request-body Pydantic model from the feature schema.

    Args:
        schema: A schema from ``credpath.common.schema_loader.load_schema`` (already validated).

    Returns:
        A model with one required, strictly typed field per model-input feature. Numeric fields
        carry the schema's bounds; categorical/ordinal fields only accept the declared categories.
    """
    fields: dict[str, Any] = {}
    for feature in schema.input_features:  # applicant-supplied: not derived, not protected
        if feature.type is FeatureType.NUMERIC and feature.bounds is not None:
            fields[feature.name] = (
                float,
                Field(
                    strict=True,
                    ge=feature.bounds.min,
                    le=feature.bounds.max,
                    allow_inf_nan=False,
                ),
            )
        elif feature.type is FeatureType.BINARY:
            fields[feature.name] = (bool, Field(strict=True))
        else:  # categorical / ordinal: the loader guarantees categories exist
            # Literal only accepts the exact declared values, so no extra strictness is needed.
            fields[feature.name] = (Literal[tuple(feature.categories or ())], Field())
    return create_model("Applicant", __config__=ConfigDict(extra="forbid", frozen=True), **fields)


def _error(status: int, key: str, **params: str | int) -> JSONResponse:
    """Error body: a list of keyed messages the client translates. Never contains input values."""
    body = {"errors": [KeyedMessage(key=key, params=dict(params)).model_dump()]}
    return JSONResponse(status_code=status, content=body)


async def _read_limited(request: Request, limit: int) -> bytes | None:
    """Read the request body, returning ``None`` as soon as it exceeds ``limit`` bytes."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        return None
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def create_app(
    *,
    policy: PolicyConfig,
    schema: FeatureSchema,
    predictor: Predictor,
    model_version: str,
    bundle_hash: str,
    max_body_bytes: int,
    clock: Callable[[], datetime] = _utc_now,
    recourse_service: RecourseService | None = None,
) -> FastAPI:
    """Create the API app. All behaviour is determined by the arguments (no module state).

    Args:
        policy: Parsed ``configs/policy.yaml``.
        schema: Loaded feature schema (``load_schema``).
        predictor: Scores applicants through the Predictor interface.
        model_version: From the bundle manifest (never typed in code).
        bundle_hash: From the verified bundle manifest.
        max_body_bytes: Request-body limit, from app config / environment.
        clock: Time source; inject a fixed clock in tests.
        recourse_service: When given, enables ``POST /v1/recourse`` and attaches already-cached
            recourse to rejected decisions.
    """
    applicant_model = build_applicant_model(schema)
    model_columns = [f.name for f in schema.model_features]  # what the predictor sees, in order
    config_hash = policy_hash(policy)
    app = FastAPI(title="CredPath API")
    body_schema = {"application/json": {"schema": applicant_model.model_json_schema()}}

    async def parse_applicant(
        request: Request,
    ) -> tuple[dict[str, Any] | None, JSONResponse | None]:
        """Read, size-limit and validate the body. Returns (values, None) or (None, error)."""
        raw = await _read_limited(request, max_body_bytes)
        if raw is None:
            return None, _error(
                _PAYLOAD_TOO_LARGE, "error.body_too_large", max_bytes=max_body_bytes
            )
        try:
            applicant = applicant_model.model_validate_json(raw)
        except ValidationError as exc:
            first = exc.errors(include_input=False, include_context=False)[0]
            if first["type"] == "json_invalid":
                return None, _error(_BAD_REQUEST, "error.invalid_json")
            field = ".".join(str(part) for part in first["loc"])
            return None, _error(
                _UNPROCESSABLE, "error.invalid_input", field=field, reason=first["type"]
            )
        return applicant.model_dump(mode="json"), None

    @app.post(
        "/v1/decisions",
        response_model=DecisionResponse,
        summary="Score one applicant",
        responses={
            _BAD_REQUEST: {"description": "Body is not valid JSON."},
            _PAYLOAD_TOO_LARGE: {"description": "Body larger than the configured limit."},
            _UNPROCESSABLE: {"description": "Field missing, unknown, out of bounds or wrong type."},
            _SERVER_ERROR: {
                "description": "A derived feature or the model produced an invalid value."
            },
        },
        # The body model is built at runtime, so document it explicitly for OpenAPI.
        openapi_extra={"requestBody": {"required": True, "content": body_schema}},
    )
    async def decide(request: Request) -> Any:
        values, failure = await parse_applicant(request)
        if failure is not None or values is None:
            return failure
        input_hash = canonical_hash(values)
        try:
            frame = schema.compute_derived(pd.DataFrame([values]))[model_columns]
            risk = float(checked_predict_proba(predictor, frame)[0])
        except FormulaEvaluationError:
            logger.error("derived_feature_failed input_hash=%s", input_hash)
            return _error(_SERVER_ERROR, "error.derived_feature_failed")
        except PredictorOutputError:
            # Log the hash only: logs never contain applicant records.
            logger.error("predictor_output_invalid input_hash=%s", input_hash)
            return _error(_SERVER_ERROR, "error.model_output_invalid")

        threshold = policy.decision.approval_threshold
        label = DecisionLabel.APPROVED if risk <= threshold else DecisionLabel.REJECTED
        decision = Decision(
            decision=label,  # decided on the exact score, then the shown score is rounded
            risk=round(risk, policy.api_guard.output_decimals),
            approval_threshold=threshold,
            input_hash=input_hash,
            provenance=Provenance(
                model_version=model_version,
                bundle_hash=bundle_hash,
                config_hash=config_hash,
                created_at=clock(),
            ),
        )
        # Fast path: attach recourse only if a previous /v1/recourse call already cached it.
        cached = (
            recourse_service.cached(values)
            if recourse_service is not None and label is DecisionLabel.REJECTED
            else None
        )
        return DecisionResponse(decision=decision, recourse=cached)

    if recourse_service is not None:
        service = recourse_service  # narrowed for the closure below

        @app.post(
            "/v1/recourse",
            response_model=RecourseResult,
            summary="Find paths to approval, with warranty, for a rejected applicant",
            responses={
                _BAD_REQUEST: {"description": "Body is not valid JSON."},
                _PAYLOAD_TOO_LARGE: {"description": "Body larger than the configured limit."},
                _UNPROCESSABLE: {
                    "description": "Field missing, unknown, out of bounds or wrong type."
                },
                _CONFLICT: {"description": "The applicant is already approved: nothing to fix."},
                _SERVER_ERROR: {"description": "Recourse could not be computed."},
            },
            openapi_extra={"requestBody": {"required": True, "content": body_schema}},
        )
        async def recourse(request: Request) -> Any:
            values, failure = await parse_applicant(request)
            if failure is not None or values is None:
                return failure
            input_hash = canonical_hash(values)
            try:
                # CPU-bound (about 0.4 s): never run it on the event loop.
                return await run_in_threadpool(service.recourse, values)
            except ApplicantNotRejectedError:
                return _error(_CONFLICT, "error.applicant_not_rejected")
            except FormulaEvaluationError:
                logger.error("derived_feature_failed input_hash=%s", input_hash)
                return _error(_SERVER_ERROR, "error.derived_feature_failed")
            except PredictorOutputError:
                logger.error("predictor_output_invalid input_hash=%s", input_hash)
                return _error(_SERVER_ERROR, "error.model_output_invalid")
            except RecourseInputError:
                logger.error("recourse_input_invalid input_hash=%s", input_hash)
                return _error(_SERVER_ERROR, "error.recourse_unavailable")

    return app
