"""Utilidades de fecha y serializacion del dominio."""

from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Marca de tiempo actual en UTC."""
    return datetime.now(UTC)


def to_iso(value: datetime | None) -> str | None:
    """Serializa una fecha a ISO-8601 UTC con sufijo Z."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_iso(value: object) -> datetime | None:
    """Reconstruye una fecha ISO tolerando valores nulos o invalidos."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def format_duration(seconds: float | None) -> str:
    """Formatea una duracion en segundos para la interfaz."""
    if seconds is None or seconds < 0:
        return "—"
    if seconds < 60:
        return f"{seconds:.0f} s"
    if seconds < 3600:
        return f"{seconds / 60:.0f} min"
    if seconds < 86_400:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86_400:.1f} d"
