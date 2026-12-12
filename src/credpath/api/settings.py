
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class AppSettings:
    service_name: str
    version: str
    host: str
    port: int
    schema_path: Path


def load_settings(config_path: Path) -> AppSettings:
    if not config_path.is_file():
        raise RuntimeError(f"Configuration file not found: {config_path}")

    try:
        data: Any = yaml.safe_load(
            config_path.read_text(encoding="utf-8")
        )
    except yaml.YAMLError as exc:
        raise RuntimeError("Invalid application YAML configuration") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Application configuration must be a YAML mapping")

    required = {
        "service_name",
        "version",
        "host",
        "port",
        "schema_path",
    }

    if set(data) != required:
        raise RuntimeError("Application configuration has missing or extra keys")

    for key in ("service_name", "version", "host", "schema_path"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise RuntimeError(f"Invalid configuration value: {key}")

    if type(data["port"]) is not int or not 1 <= data["port"] <= 65535:
        raise RuntimeError("Invalid application port")

    schema_path = Path(data["schema_path"])
    if not schema_path.is_absolute():
        schema_path = config_path.resolve().parent.parent / schema_path

    return AppSettings(
        service_name=data["service_name"],
        version=data["version"],
        host=data["host"],
        port=data["port"],
        schema_path=schema_path.resolve(),
    )


def load_settings_from_env() -> AppSettings:
    config_value = os.environ.get("CREDPATH_CONFIG")

    if not config_value:
        raise RuntimeError("Set the CREDPATH_CONFIG environment variable")

    return load_settings(Path(config_value))
