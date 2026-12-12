

import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from credpath.api.settings import (
    AppSettings,
    load_settings_from_env,
)


def schema_is_available(settings: AppSettings) -> bool:
    if not settings.schema_path.is_file():
        return False

    try:
        schema = yaml.safe_load(
            settings.schema_path.read_text(encoding="utf-8")
        )
    except (OSError, yaml.YAMLError):
        return False

    return isinstance(schema, dict)


def create_app(settings: AppSettings) -> FastAPI:
    app = FastAPI(
        title=settings.service_name,
        version=settings.version,
        description="CredPath explainable credit decision API",
    )

    @app.get("/healthz", tags=["Health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["Health"])
    def readiness_check():
        if not schema_is_available(settings):
            return JSONResponse(
                status_code=503,
                content={
                    "key": "service.not_ready",
                    "params": {},
                },
            )

        return {"status": "ready"}

    @app.get("/version", tags=["System"])
    def get_version() -> dict[str, str]:
        return {
            "name": settings.service_name,
            "version": settings.version,
        }

    @app.get("/v1/schema", tags=["Schema"])
    def get_schema():
        if not schema_is_available(settings):
            return JSONResponse(
                status_code=503,
                content={
                    "key": "schema.not_available",
                    "params": {},
                },
            )

        schema = yaml.safe_load(
            settings.schema_path.read_text(encoding="utf-8")
        )
        return schema

    return app


app = create_app(load_settings_from_env())
