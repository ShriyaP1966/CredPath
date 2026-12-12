import hmac
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

import pandas as pd
import yaml
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from starlette.concurrency import run_in_threadpool

from credpath.api.audit import AuditLog
from credpath.api.settings import (
    AppSettings,
    load_settings_from_env,
)
from credpath.common.errors import (
    ApplicantNotRejectedError,
    FormulaEvaluationError,
    PredictorOutputError,
    RecourseInputError,
)
from credpath.common.hashing import canonical_hash
from credpath.common.models import (
    AuditEventType,
    Decision,
    DecisionLabel,
    DecisionResponse,
    KeyedMessage,
    checked_predict_proba,
)
from credpath.common.schema_models import FeatureSchema, FeatureType
from credpath.ml.bundle import BundleVerificationError, load_bundle
from credpath.recourse.service import (
    InMemoryRecourseCache,
    RecourseAssets,
    RecourseService,
)

# HTTP status codes are allowed constants (rules: "Allowed constants").
_BAD_REQUEST = 400
_UNAUTHORIZED = 401
_PAYLOAD_TOO_LARGE = 413
_CONFLICT = 409
_UNPROCESSABLE = 422
_SERVER_ERROR = 500
_SERVICE_UNAVAILABLE = 503


def _utc_now() -> datetime:
    return datetime.now(UTC)


def build_applicant_model(schema: FeatureSchema) -> type[BaseModel]:
    """Build the request-body Pydantic model from the feature schema.

    Args:
        schema: A validated feature schema from the bundle.

    Returns:
        A model with one required, strictly typed field per applicant-supplied feature. Numeric
        fields carry the schema's bounds; categorical/ordinal fields only accept declared
        categories. Unknown fields are rejected (``extra="forbid"``).
    """
    fields: dict[str, Any] = {}
    for feature in schema.input_features:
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
        else:
            fields[feature.name] = (
                Literal[tuple(feature.categories or ())],
                Field(),
            )
    return create_model("Applicant", __config__=ConfigDict(extra="forbid", frozen=True), **fields)


def _keyed_error(status: int, key: str, **params: Any) -> JSONResponse:
    """Error body: keyed messages the client translates. Never contains input values."""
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
    settings: AppSettings | None = None,
    *,
    clock: Callable[[], datetime] = _utc_now,
) -> FastAPI:
    """Build the API application.

    Args:
        settings: Application settings. When ``None`` the settings are read from
            ``CREDPATH_CONFIG`` at startup.
        clock: Time source; inject a fixed clock in tests.
    """
    if settings is None:
        settings = load_settings_from_env()

    app = FastAPI(
        title=settings.service_name,
        version=settings.version,
        description="CredPath explainable credit decision API",
    )

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-API-Key"],
        )

    audit = AuditLog()

    # The bundle is loaded once, at startup, and shared across requests. A failure here is
    # reported by /readyz rather than crashing the process, so the service stays reachable.
    service: RecourseService | None = None
    applicant_model: type[BaseModel] | None = None
    schema: FeatureSchema | None = None
    predictor: Any = None
    model_columns: list[str] = []
    approval_threshold: float = 0.0
    output_decimals: int = 0
    if settings.bundle_dir is not None:
        try:
            bundle = load_bundle(settings.bundle_dir)
            assets = RecourseAssets.from_bundle(bundle)
            service = RecourseService(
                assets,
                InMemoryRecourseCache(max_entries=settings.recourse_cache_entries),
            )
            schema = assets.schema
            predictor = assets.predictor
            applicant_model = build_applicant_model(schema)
            model_columns = [f.name for f in schema.model_features]
            approval_threshold = assets.policy.decision.approval_threshold
            output_decimals = assets.policy.api_guard.output_decimals
        except (BundleVerificationError, OSError, ValueError):
            service = None

    body_schema: dict[str, Any] | None = None
    if applicant_model is not None:
        body_schema = {"application/json": {"schema": applicant_model.model_json_schema()}}

    @app.middleware("http")
    async def api_key_guard(request: Request, call_next: Any) -> Any:
        """Require X-API-Key on every request except health checks, when a key is configured."""
        if settings.api_key is None or request.url.path in {"/healthz", "/readyz"}:
            return await call_next(request)
        provided = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(provided, settings.api_key):
            return _keyed_error(_UNAUTHORIZED, "error.unauthorized")
        return await call_next(request)

    async def parse_applicant(
        request: Request,
    ) -> tuple[dict[str, Any] | None, JSONResponse | None]:
        """Read, size-limit and validate the body. Returns (values, None) or (None, error)."""
        if applicant_model is None:
            return None, _keyed_error(_SERVICE_UNAVAILABLE, "schema.not_available")
        raw = await _read_limited(request, settings.max_body_bytes)
        if raw is None:
            return None, _keyed_error(
                _PAYLOAD_TOO_LARGE,
                "error.body_too_large",
                max_bytes=settings.max_body_bytes,
            )
        try:
            applicant = applicant_model.model_validate_json(raw)
        except ValidationError as exc:
            first = exc.errors(include_input=False, include_context=False)[0]
            if first["type"] == "json_invalid":
                return None, _keyed_error(_BAD_REQUEST, "error.invalid_json")
            field = ".".join(str(part) for part in first["loc"])
            return None, _keyed_error(
                _UNPROCESSABLE,
                "error.invalid_input",
                field=field,
                reason=first["type"],
            )
        return applicant.model_dump(mode="json"), None

    @app.get("/healthz", tags=["Health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["Health"], response_model=None)
    def readiness_check() -> dict[str, Any] | JSONResponse:
        checks: dict[str, Any] = {}
        if settings.api_key is None:
            checks["api_key"] = "not_configured"
        if service is None:
            return JSONResponse(
                status_code=_SERVICE_UNAVAILABLE,
                content={"key": "service.not_ready", "params": {}},
            )
        return {"status": "ready", "checks": checks}

    @app.get("/version", tags=["System"])
    def get_version() -> dict[str, str]:
        return {
            "name": settings.service_name,
            "version": settings.version,
        }

    @app.get("/v1/schema", tags=["Schema"], response_model=None)
    def get_schema() -> dict[str, Any] | JSONResponse:
        if settings.bundle_dir is None:
            return JSONResponse(
                status_code=_SERVICE_UNAVAILABLE,
                content={"key": "schema.not_available", "params": {}},
            )
        schema_file = settings.bundle_dir / "schema.yaml"
        try:
            schema_data = yaml.safe_load(schema_file.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            return JSONResponse(
                status_code=_SERVICE_UNAVAILABLE,
                content={"key": "schema.not_available", "params": {}},
            )
        if not isinstance(schema_data, dict):
            return JSONResponse(
                status_code=_SERVICE_UNAVAILABLE,
                content={"key": "schema.not_available", "params": {}},
            )
        return schema_data

    @app.get("/v1/audit/verify", tags=["Audit"])
    def verify_audit() -> dict[str, Any]:
        intact, broken_index = audit.verify()
        return {
            "intact": intact,
            "entries": len(audit),
            "first_broken_index": broken_index,
        }

    @app.post(
        "/v1/decisions",
        response_model=DecisionResponse,
        summary="Score one applicant",
        responses={
            _BAD_REQUEST: {"description": "Body is not valid JSON."},
            _PAYLOAD_TOO_LARGE: {"description": "Body larger than the configured limit."},
            _UNPROCESSABLE: {"description": "Field missing, unknown, out of bounds or wrong type."},
            _SERVICE_UNAVAILABLE: {"description": "The model bundle is not loaded."},
            _SERVER_ERROR: {
                "description": "A derived feature or the model produced an invalid value."
            },
        },
        openapi_extra=(
            {"requestBody": {"required": True, "content": body_schema}}
            if body_schema is not None
            else None
        ),
    )
    async def decide(request: Request) -> Any:
        values, failure = await parse_applicant(request)
        if failure is not None or values is None:
            return failure
        if schema is None or predictor is None:
            return _keyed_error(_SERVICE_UNAVAILABLE, "schema.not_available")
        input_hash = canonical_hash(values)
        try:
            frame = schema.compute_derived(pd.DataFrame([values]))[model_columns]
            risk = float(checked_predict_proba(predictor, frame)[0])
        except FormulaEvaluationError:
            audit.append(
                clock().isoformat(),
                AuditEventType.DECISION.value,
                input_hash=input_hash,
                metadata={"outcome": "derived_feature_failed"},
            )
            return _keyed_error(_SERVER_ERROR, "error.derived_feature_failed")
        except PredictorOutputError:
            audit.append(
                clock().isoformat(),
                AuditEventType.DECISION.value,
                input_hash=input_hash,
                metadata={"outcome": "model_output_invalid"},
            )
            return _keyed_error(_SERVER_ERROR, "error.model_output_invalid")

        label = DecisionLabel.APPROVED if risk <= approval_threshold else DecisionLabel.REJECTED
        decision = Decision(
            decision=label,
            risk=round(risk, output_decimals),
            approval_threshold=approval_threshold,
            input_hash=input_hash,
            provenance=service.provenance,  # type: ignore[union-attr]
        )
        # Fast path: attach recourse only if a previous /v1/recourse call already cached it.
        cached = (
            service.cached(values)  # type: ignore[union-attr]
            if label is DecisionLabel.REJECTED
            else None
        )
        audit.append(
            clock().isoformat(),
            AuditEventType.DECISION.value,
            input_hash=input_hash,
            metadata={"decision": label.value, "recourse_attached": cached is not None},
        )
        return DecisionResponse(decision=decision, recourse=cached)

    if service is not None:
        shared_service = service

        @app.post(
            "/v1/recourse",
            response_model=None,
            summary="Find paths to approval, with warranty, for a rejected applicant",
            responses={
                _BAD_REQUEST: {"description": "Body is not valid JSON."},
                _PAYLOAD_TOO_LARGE: {"description": "Body larger than the configured limit."},
                _UNPROCESSABLE: {
                    "description": "Field missing, unknown, out of bounds or wrong type."
                },
                _CONFLICT: {"description": "The applicant is already approved."},
                _SERVICE_UNAVAILABLE: {"description": "The model bundle is not loaded."},
                _SERVER_ERROR: {"description": "Recourse could not be computed."},
            },
            openapi_extra=(
                {"requestBody": {"required": True, "content": body_schema}}
                if body_schema is not None
                else None
            ),
        )
        async def recourse(request: Request) -> Any:
            values, failure = await parse_applicant(request)
            if failure is not None or values is None:
                return failure
            input_hash = canonical_hash(values)
            try:
                # CPU-bound: never run it on the event loop.
                result = await run_in_threadpool(shared_service.recourse, values)
            except ApplicantNotRejectedError:
                return _keyed_error(_CONFLICT, "error.applicant_not_rejected")
            except FormulaEvaluationError:
                return _keyed_error(_SERVER_ERROR, "error.derived_feature_failed")
            except PredictorOutputError:
                return _keyed_error(_SERVER_ERROR, "error.model_output_invalid")
            except RecourseInputError:
                return _keyed_error(_SERVER_ERROR, "error.recourse_unavailable")
            audit.append(
                clock().isoformat(),
                AuditEventType.RECOURSE.value,
                input_hash=input_hash,
                metadata={"status": result.status.value},
            )
            return result

    return app


def create_app_from_env() -> FastAPI:
    """Uvicorn/ASGI factory: settings are read at startup, not at module import."""
    return create_app()
