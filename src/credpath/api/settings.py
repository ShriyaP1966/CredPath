import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# Environment variable names for deployment overrides (names only; values never live in code).
ENV_HOST = "CREDPATH_API_HOST"
ENV_PORT = "CREDPATH_API_PORT"
ENV_CORS_ORIGINS = "CREDPATH_CORS_ORIGINS"
ENV_API_KEY = "CREDPATH_API_KEY"
ENV_BUNDLE = "CREDPATH_BUNDLE"


@dataclass(frozen=True)
class AppSettings:
    service_name: str
    version: str
    host: str
    port: int
    bundle_dir: Path | None
    cors_origins: tuple[str, ...]
    api_key: str | None
    max_body_bytes: int
    recourse_cache_entries: int


def load_settings(config_path: Path) -> AppSettings:
    if not config_path.is_file():
        raise RuntimeError(f"Configuration file not found: {config_path}")

    try:
        data: Any = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RuntimeError("Invalid application YAML configuration") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Application configuration must be a YAML mapping")

    required = {
        "service_name",
        "version",
        "host",
        "port",
        "bundle_dir",
        "max_body_bytes",
        "recourse_cache_entries",
    }

    if set(data) != required:
        raise RuntimeError("Application configuration has missing or extra keys")

    for key in ("service_name", "version", "host", "bundle_dir"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise RuntimeError(f"Invalid configuration value: {key}")

    if type(data["port"]) is not int or not 1 <= data["port"] <= 65535:
        raise RuntimeError("Invalid application port")

    if type(data["max_body_bytes"]) is not int or data["max_body_bytes"] < 1:
        raise RuntimeError("Invalid max_body_bytes")

    if type(data["recourse_cache_entries"]) is not int or data["recourse_cache_entries"] < 1:
        raise RuntimeError("Invalid recourse_cache_entries")

    bundle_dir = Path(data["bundle_dir"])
    if not bundle_dir.is_absolute():
        bundle_dir = config_path.resolve().parent.parent / bundle_dir

    # Deployment overrides: environment wins over the YAML file, so one config file works
    # everywhere and secrets never live in the repository.
    host = os.environ.get(ENV_HOST) or data["host"]
    port_value = os.environ.get(ENV_PORT)
    port = int(port_value) if port_value else data["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise RuntimeError("Invalid application port")

    bundle_override = os.environ.get(ENV_BUNDLE)
    if bundle_override:
        bundle_dir = Path(bundle_override)
        if not bundle_dir.is_absolute():
            bundle_dir = config_path.resolve().parent.parent / bundle_dir

    cors_raw = os.environ.get(ENV_CORS_ORIGINS, "")
    cors_origins = tuple(origin.strip() for origin in cors_raw.split(",") if origin.strip())

    api_key = os.environ.get(ENV_API_KEY) or None

    return AppSettings(
        service_name=data["service_name"],
        version=data["version"],
        host=host,
        port=port,
        bundle_dir=bundle_dir.resolve(),
        cors_origins=cors_origins,
        api_key=api_key,
        max_body_bytes=data["max_body_bytes"],
        recourse_cache_entries=data["recourse_cache_entries"],
    )


def load_settings_from_env() -> AppSettings:
    config_value = os.environ.get("CREDPATH_CONFIG")

    if not config_value:
        raise RuntimeError("Set the CREDPATH_CONFIG environment variable")

    return load_settings(Path(config_value))
