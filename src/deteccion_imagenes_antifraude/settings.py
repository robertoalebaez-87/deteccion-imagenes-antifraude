"""Configuracion centralizada de la plataforma antifraude.

La configuracion del motor de scoring sigue viviendo en `config.py` (TOML +
entorno). Este modulo agrupa los parametros de la plataforma empresarial:
persistencia, seguridad, almacenamiento de evidencia, correo y limites de
ingesta.

Precedencia: defaults < `.deteccion/config.toml` (`[platform]`) < entorno.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from .errors import ConfigurationError

DEFAULT_CONFIG_PATH = Path(".deteccion/config.toml")
DEFAULT_ENV_PATH = Path(".env")
DEFAULT_DATABASE_PATH = Path(".deteccion/antifraude.db")
DEFAULT_STORAGE_DIR = Path(".deteccion/cases")
DEFAULT_SECRET_PATH = Path(".deteccion/jwt.secret")
DEFAULT_ADMIN_EMAIL = "admin@antifraude.local"
DEFAULT_ADMIN_PASSWORD = "Antifraude2026!"

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})

_ENV_KEYS = {
    "app_name": "DETECCION_APP_NAME",
    "database_path": "DETECCION_DATABASE_PATH",
    "storage_dir": "DETECCION_STORAGE_DIR",
    "secret_file": "DETECCION_SECRET_FILE",
    "jwt_secret": "DETECCION_JWT_SECRET",
    "jwt_ttl_minutes": "DETECCION_JWT_TTL_MINUTES",
    "cookie_secure": "DETECCION_COOKIE_SECURE",
    "cors_origins": "DETECCION_CORS_ORIGINS",
    "trusted_hosts": "DETECCION_TRUSTED_HOSTS",
    "docs_enabled": "DETECCION_DOCS_ENABLED",
    "max_upload_bytes": "DETECCION_MAX_UPLOAD_BYTES",
    "max_batch_files": "DETECCION_MAX_BATCH_FILES",
    "url_fetch_timeout_seconds": "DETECCION_URL_FETCH_TIMEOUT_SECONDS",
    "sla_assignment_minutes": "DETECCION_SLA_ASSIGNMENT_MINUTES",
    "sla_review_hours": "DETECCION_SLA_REVIEW_HOURS",
    "sla_close_hours": "DETECCION_SLA_CLOSE_HOURS",
    "smtp_host": "DETECCION_SMTP_HOST",
    "smtp_port": "DETECCION_SMTP_PORT",
    "smtp_username": "DETECCION_SMTP_USERNAME",
    "smtp_password": "DETECCION_SMTP_PASSWORD",
    "smtp_from": "DETECCION_SMTP_FROM",
    "smtp_starttls": "DETECCION_SMTP_STARTTLS",
    "smtp_ssl": "DETECCION_SMTP_SSL",
    "admin_email": "DETECCION_ADMIN_EMAIL",
    "admin_password": "DETECCION_ADMIN_PASSWORD",
    "model_revision": "DETECCION_MODEL_REVISION",
    "ai_provider": "DETECCION_AI_PROVIDER",
    "ollama_url": "DETECCION_OLLAMA_URL",
    "ollama_model": "DETECCION_OLLAMA_MODEL",
    "ai_timeout_seconds": "DETECCION_AI_TIMEOUT_SECONDS",
    "embedding_provider": "DETECCION_EMBEDDING_PROVIDER",
    "ollama_embedding_model": "DETECCION_OLLAMA_EMBEDDING_MODEL",
}

_INT_KEYS = frozenset(
    {
        "jwt_ttl_minutes",
        "max_upload_bytes",
        "max_batch_files",
        "smtp_port",
        "sla_assignment_minutes",
        "sla_review_hours",
        "sla_close_hours",
    }
)
_FLOAT_KEYS = frozenset({"url_fetch_timeout_seconds", "ai_timeout_seconds"})
_BOOL_KEYS = frozenset({"cookie_secure", "smtp_starttls", "smtp_ssl", "docs_enabled"})


@dataclass(frozen=True, slots=True)
class Settings:
    """Configuracion efectiva de la plataforma."""

    app_name: str = "Antifraude · Plataforma de análisis"
    database_path: Path = DEFAULT_DATABASE_PATH
    storage_dir: Path = DEFAULT_STORAGE_DIR
    secret_file: Path = DEFAULT_SECRET_PATH
    jwt_secret: str = ""
    jwt_ttl_minutes: int = 480
    cookie_name: str = "antifraude_session"
    cookie_secure: bool = False
    cors_origins: tuple[str, ...] = ()
    #: Hosts aceptados por TrustedHostMiddleware (vacio = sin restriccion).
    trusted_hosts: tuple[str, ...] = ()
    #: Expone /api/docs y /api/openapi.json; desactivar en produccion.
    docs_enabled: bool = True
    max_upload_bytes: int = 10 * 1024 * 1024
    max_batch_files: int = 20
    url_fetch_timeout_seconds: float = 10.0
    sla_assignment_minutes: int = 60
    sla_review_hours: int = 24
    sla_close_hours: int = 72
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "antifraude@localhost"
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    admin_email: str = DEFAULT_ADMIN_EMAIL
    admin_password: str = DEFAULT_ADMIN_PASSWORD
    #: Revision del modelo en Hugging Face; vacia usa la fijada por inference.
    model_revision: str = ""
    #: Proveedor de IA opcional: "none" (por defecto) u "ollama".
    ai_provider: str = "none"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = ""
    ai_timeout_seconds: float = 60.0
    #: Proveedor de embeddings para búsqueda semántica: "none" u "ollama".
    embedding_provider: str = "none"
    ollama_embedding_model: str = ""

    def __post_init__(self) -> None:
        if not self.jwt_secret:
            raise ValueError("jwt_secret no puede estar vacio")
        if len(self.jwt_secret) < 32:
            raise ValueError("jwt_secret debe tener al menos 32 caracteres")
        if not 5 <= self.jwt_ttl_minutes <= 10_080:
            raise ValueError("jwt_ttl_minutes debe estar entre 5 y 10080")
        if self.max_upload_bytes <= 0:
            raise ValueError("max_upload_bytes debe ser mayor que 0")
        if self.max_batch_files <= 0:
            raise ValueError("max_batch_files debe ser mayor que 0")
        if self.url_fetch_timeout_seconds <= 0:
            raise ValueError("url_fetch_timeout_seconds debe ser mayor que 0")
        if min(self.sla_assignment_minutes, self.sla_review_hours, self.sla_close_hours) <= 0:
            raise ValueError("los objetivos de SLA deben ser mayores que 0")
        if any(origin.strip() == "*" for origin in self.cors_origins):
            raise ValueError("cors_origins no puede contener '*' con credenciales")
        if any(
            not origin.strip().startswith(("http://", "https://")) for origin in self.cors_origins
        ):
            raise ValueError("cors_origins debe usar http:// o https://")
        if self.ai_provider not in {"none", "ollama"}:
            raise ValueError("ai_provider debe ser 'none' u 'ollama'")
        if self.ai_provider == "ollama" and not self.ollama_model.strip():
            raise ValueError("ollama_model es obligatorio cuando ai_provider=ollama")
        if not self.ollama_url.strip().startswith(("http://", "https://")):
            raise ValueError("ollama_url debe usar http:// o https://")
        if self.ai_timeout_seconds <= 0:
            raise ValueError("ai_timeout_seconds debe ser mayor que 0")
        if self.embedding_provider not in {"none", "ollama"}:
            raise ValueError("embedding_provider debe ser 'none' u 'ollama'")
        if self.embedding_provider == "ollama" and not self.ollama_embedding_model.strip():
            raise ValueError(
                "ollama_embedding_model es obligatorio cuando embedding_provider=ollama"
            )

    @property
    def smtp_configured(self) -> bool:
        """Indica si hay un servidor SMTP utilizable para enviar reportes."""
        return bool(self.smtp_host and self.smtp_from)

    def ensure_directories(self) -> None:
        """Crea los directorios de datos con permisos razonables."""
        for path in (self.database_path.parent, self.storage_dir, self.secret_file.parent):
            path.mkdir(parents=True, exist_ok=True)
            _restrict_permissions(path, 0o700)


def load_settings(
    path: Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    """Construye la configuracion efectiva de la plataforma.

    Las rutas relativas se resuelven contra el directorio de trabajo actual.
    Si no hay `jwt_secret` explicito, se genera y persiste en `secret_file`
    para que las sesiones sobrevivan a los reinicios del proceso.
    """
    env = os.environ if environ is None else environ
    if environ is None:
        # `.env` es opcional y nunca sobreescribe variables ya exportadas.
        load_dotenv(DEFAULT_ENV_PATH, override=False)
        env = os.environ
    source = DEFAULT_CONFIG_PATH if path is None else path
    values: dict[str, Any] = {
        "app_name": Settings.app_name,
        "database_path": DEFAULT_DATABASE_PATH,
        "storage_dir": DEFAULT_STORAGE_DIR,
        "secret_file": DEFAULT_SECRET_PATH,
        "jwt_ttl_minutes": 480,
        "cookie_secure": False,
        "cors_origins": (),
        "trusted_hosts": (),
        "docs_enabled": True,
        "max_upload_bytes": 10 * 1024 * 1024,
        "max_batch_files": 20,
        "url_fetch_timeout_seconds": 10.0,
        "sla_assignment_minutes": 60,
        "sla_review_hours": 24,
        "sla_close_hours": 72,
        "smtp_host": "",
        "smtp_port": 587,
        "smtp_username": "",
        "smtp_password": "",
        "smtp_from": "antifraude@localhost",
        "smtp_starttls": True,
        "smtp_ssl": False,
        "admin_email": DEFAULT_ADMIN_EMAIL,
        "admin_password": DEFAULT_ADMIN_PASSWORD,
        "model_revision": "",
        "ai_provider": "none",
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_model": "",
        "ai_timeout_seconds": 60.0,
        "embedding_provider": "none",
        "ollama_embedding_model": "",
    }
    values.update(_read_platform_section(source))
    values.update(_environment_overrides(env))
    values["jwt_secret"] = _resolve_jwt_secret(values, env)

    try:
        settings = Settings(
            app_name=str(values["app_name"]),
            database_path=Path(values["database_path"]),
            storage_dir=Path(values["storage_dir"]),
            secret_file=Path(values["secret_file"]),
            jwt_secret=str(values["jwt_secret"]),
            jwt_ttl_minutes=int(values["jwt_ttl_minutes"]),
            cookie_secure=bool(values["cookie_secure"]),
            cors_origins=_as_tuple(values["cors_origins"]),
            trusted_hosts=_as_tuple(values["trusted_hosts"]),
            docs_enabled=bool(values["docs_enabled"]),
            max_upload_bytes=int(values["max_upload_bytes"]),
            max_batch_files=int(values["max_batch_files"]),
            url_fetch_timeout_seconds=float(values["url_fetch_timeout_seconds"]),
            sla_assignment_minutes=int(values["sla_assignment_minutes"]),
            sla_review_hours=int(values["sla_review_hours"]),
            sla_close_hours=int(values["sla_close_hours"]),
            smtp_host=str(values["smtp_host"]),
            smtp_port=int(values["smtp_port"]),
            smtp_username=str(values["smtp_username"]),
            smtp_password=str(values["smtp_password"]),
            smtp_from=str(values["smtp_from"]),
            smtp_starttls=bool(values["smtp_starttls"]),
            smtp_ssl=bool(values["smtp_ssl"]),
            admin_email=str(values["admin_email"]),
            admin_password=str(values["admin_password"]),
            model_revision=str(values["model_revision"]),
            ai_provider=str(values["ai_provider"]).strip().lower(),
            ollama_url=str(values["ollama_url"]),
            ollama_model=str(values["ollama_model"]),
            ai_timeout_seconds=float(values["ai_timeout_seconds"]),
            embedding_provider=str(values["embedding_provider"]).strip().lower(),
            ollama_embedding_model=str(values["ollama_embedding_model"]),
        )
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"configuracion de plataforma invalida: {exc}") from exc
    return settings


def _read_platform_section(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(f"no se pudo leer la configuracion: {path}") from exc
    section = data.get("platform", {})
    if not isinstance(section, dict):
        raise ConfigurationError("la seccion [platform] debe ser una tabla TOML")
    return {str(key): value for key, value in section.items()}


def _environment_overrides(env: Mapping[str, str]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for field, variable in _ENV_KEYS.items():
        if variable not in env:
            continue
        raw = env[variable]
        if field in _INT_KEYS:
            try:
                overrides[field] = int(raw)
            except ValueError as exc:
                raise ConfigurationError(f"valor invalido en {variable}: {raw}") from exc
        elif field in _FLOAT_KEYS:
            try:
                overrides[field] = float(raw)
            except ValueError as exc:
                raise ConfigurationError(f"valor invalido en {variable}: {raw}") from exc
        elif field in _BOOL_KEYS:
            overrides[field] = raw.strip().lower() in _TRUE_VALUES
        elif field in ("cors_origins", "trusted_hosts"):
            overrides[field] = tuple(item.strip() for item in raw.split(",") if item.strip())
        else:
            overrides[field] = raw
    return overrides


def _resolve_jwt_secret(values: Mapping[str, Any], env: Mapping[str, str]) -> str:
    explicit = env.get("DETECCION_JWT_SECRET") or str(values.get("jwt_secret") or "")
    if explicit:
        return explicit
    secret_path = Path(values["secret_file"])
    try:
        if secret_path.is_file():
            stored = secret_path.read_text(encoding="utf-8").strip()
            if len(stored) >= 32:
                return stored
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_urlsafe(48)
        secret_path.write_text(generated + "\n", encoding="utf-8")
        _restrict_permissions(secret_path)
        return generated
    except OSError as exc:
        raise ConfigurationError(
            f"no se pudo preparar el secreto JWT en {secret_path}: {exc}"
        ) from exc


def _restrict_permissions(path: Path, mode: int = 0o600) -> None:
    """Limita el acceso al archivo o directorio a su propietario (mejor esfuerzo)."""
    with contextlib.suppress(OSError):
        path.chmod(mode)


def _as_tuple(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(item.strip() for item in value.split(",") if item.strip())
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return ()
