import hmac
from typing import Any

import yaml
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from credpath.api.audit import AuditLog
from credpath.api.settings import (
    AppSettings,
    load_settings_from_env,
)
from credpath.common.models import KeyedMessage

# Name of the feature-schema file inside a model bundle directory (bundle format, see
# docs/bundle-format.md). Fixed by the bundle contract, so a constant is correct here.
SCHEMA_FILENAME = "schema.yaml"

# HTTP status codes are allowed constants (rules: "Allowed constants").
_UNAUTHORIZED = 401
_SERVICE_UNAVAILABLE = 503


def read_bundle_schema(settings: AppSettings) -> dict[str, Any] | None:
    """Return the parsed feature schema from the configured bundle, or ``None`` if unusable."""
    if settings.bundle_dir is None:
        return None
    schema_file = settings.bundle_dir / SCHEMA_FILENAME
    if not schema_file.is_file():
        return None

    try:
        schema = yaml.safe_load(schema_file.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None

    return schema if isinstance(schema, dict) else None


def _keyed_error(status: int, key: str, **params: Any) -> JSONResponse:
    """Error body: keyed messages the client translates. Never contains input values."""
    body = {"errors": [KeyedMessage(key=key, params=dict(params)).model_dump()]}
    return JSONResponse(status_code=status, content=body)


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Build the API application.

    Args:
        settings: Application settings. When ``None`` (uvicorn, tests without overrides) the
            settings are read from ``CREDPATH_CONFIG`` at startup.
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

    @app.middleware("http")
    async def api_key_guard(request: Request, call_next: Any) -> Any:
        """Require X-API-Key on every request except health checks, when a key is configured."""
        if settings.api_key is None or request.url.path in {"/healthz", "/readyz"}:
            return await call_next(request)
        provided = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(provided, settings.api_key):
            return _keyed_error(_UNAUTHORIZED, "error.unauthorized")
        return await call_next(request)

    @app.get("/healthz", tags=["Health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["Health"], response_model=None)
    def readiness_check() -> dict[str, Any] | JSONResponse:
        checks: dict[str, Any] = {}
        if settings.api_key is None:
            checks["api_key"] = "not_configured"
        if read_bundle_schema(settings) is None:
            return JSONResponse(
                status_code=_SERVICE_UNAVAILABLE,
                content={
                    "key": "service.not_ready",
                    "params": {},
                },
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
        schema = read_bundle_schema(settings)
        if schema is None:
            return JSONResponse(
                status_code=_SERVICE_UNAVAILABLE,
                content={
                    "key": "schema.not_available",
                    "params": {},
                },
            )
        return schema

    @app.get("/v1/audit/verify", tags=["Audit"])
    def verify_audit() -> dict[str, Any]:
        intact, broken_index = audit.verify()
        return {
            "intact": intact,
            "entries": len(audit),
            "first_broken_index": broken_index,
        }

    return app


def create_app_from_env() -> FastAPI:
    """Uvicorn/ASGI factory: settings are read at startup, not at module import."""
    return create_app()
