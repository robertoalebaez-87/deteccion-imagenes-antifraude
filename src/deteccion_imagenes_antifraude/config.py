"""Carga de configuracion con precedencia entorno > TOML > defaults."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from .entities import Configuration
from .errors import ConfigurationError

DEFAULT_CONFIG_PATH = Path(".deteccion/config.toml")

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})

_FLOAT_KEYS = ("threshold", "confidence_floor")
_INT_KEYS = ("retention_days",)
_STR_KEYS = ("audit_path", "hf_token_env", "image_dir")
_ENV_KEYS = {
    "threshold": "DETECCION_THRESHOLD",
    "confidence_floor": "DETECCION_CONFIDENCE_FLOOR",
    "retention_days": "DETECCION_RETENTION_DAYS",
    "audit_path": "DETECCION_AUDIT_PATH",
    "external_fallback": "DETECCION_EXTERNAL_FALLBACK",
    "hf_token_env": "DETECCION_HF_TOKEN_ENV",
    "image_dir": "DETECCION_IMAGE_DIR",
}


def load_config(
    path: Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Configuration:
    """Construye la configuracion efectiva.

    Precedencia: valores por defecto < archivo TOML < variables de entorno. Los
    overrides de la CLI se aplican despues, fuera de esta funcion.
    """
    env = os.environ if environ is None else environ
    source = DEFAULT_CONFIG_PATH if path is None else path
    config = Configuration()
    config = _apply_mapping(config, _read_toml(source))
    config = _apply_env(config, env)
    return config


def _read_toml(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(f"no se pudo leer la configuracion: {path}") from exc


def _apply_mapping(config: Configuration, data: Mapping[str, object]) -> Configuration:
    try:
        return _replace_with(config, data)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"configuracion invalida: {exc}") from exc


def _apply_env(config: Configuration, env: Mapping[str, str]) -> Configuration:
    data: dict[str, object] = {}
    for field, variable in _ENV_KEYS.items():
        if variable not in env:
            continue
        raw = env[variable]
        try:
            if field in _FLOAT_KEYS:
                data[field] = float(raw)
            elif field in _INT_KEYS:
                data[field] = int(raw)
            elif field == "external_fallback":
                data[field] = raw.strip().lower() in _TRUE_VALUES
            else:
                data[field] = raw
        except ValueError as exc:
            raise ConfigurationError(f"valor invalido en {variable}: {raw}") from exc
    return _apply_mapping(config, data)


def _replace_with(config: Configuration, data: Mapping[str, object]) -> Configuration:
    overrides: dict[str, object] = {}
    for field in _FLOAT_KEYS:
        if field in data:
            overrides[field] = float(data[field])
    for field in _INT_KEYS:
        if field in data:
            overrides[field] = int(data[field])
    for field in _STR_KEYS:
        if field in data:
            overrides[field] = str(data[field])
    if "external_fallback" in data:
        value = data["external_fallback"]
        if isinstance(value, bool):
            overrides["external_fallback"] = value
        else:
            overrides["external_fallback"] = str(value).strip().lower() in _TRUE_VALUES
    return replace(config, **overrides)
