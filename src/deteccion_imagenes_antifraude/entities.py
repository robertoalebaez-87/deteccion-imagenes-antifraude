"""Entidades de dominio del scoring auditable."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

Label = Literal["real", "fake"]
Source = Literal["local", "external"]
Recommendation = Literal["review_priority", "standard_flow"]
ImageFormat = Literal["jpeg", "png", "webp"]

_HEX_DIGITS = frozenset("0123456789abcdef")


def _ensure_unit_interval(name: str, value: float) -> None:
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} debe estar en [0, 1], recibido {value}")


def _to_iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("created_at debe incluir zona horaria")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Resultado inmutable y auditable de una evaluacion."""

    image_hash: str
    label: Label
    score: float
    model_version: str
    threshold: float
    source: Source
    low_confidence: bool
    recommendation: Recommendation
    created_at: datetime
    retention_days: int

    def __post_init__(self) -> None:
        if len(self.image_hash) != 64 or set(self.image_hash.lower()) - _HEX_DIGITS:
            raise ValueError("image_hash debe ser un SHA-256 hexadecimal de 64 caracteres")
        _ensure_unit_interval("score", self.score)
        _ensure_unit_interval("threshold", self.threshold)
        if not self.model_version:
            raise ValueError("model_version no puede estar vacio")
        if self.retention_days <= 0:
            raise ValueError("retention_days debe ser mayor que 0")
        _to_iso_utc(self.created_at)

    def as_record(self) -> dict[str, object]:
        """Serializa la evaluacion al registro auditable."""
        return {
            "image_hash": self.image_hash,
            "label": self.label,
            "score": self.score,
            "model_version": self.model_version,
            "threshold": self.threshold,
            "source": self.source,
            "low_confidence": self.low_confidence,
            "recommendation": self.recommendation,
            "created_at": _to_iso_utc(self.created_at),
            "retention_days": self.retention_days,
        }


@dataclass(frozen=True, slots=True)
class AnalyzedImage:
    """Imagen de entrada identificada de forma estable."""

    path: str
    image_hash: str
    size_bytes: int
    format: ImageFormat


@dataclass(frozen=True, slots=True)
class Configuration:
    """Parametros que gobiernan la evaluacion."""

    threshold: float = 0.5
    confidence_floor: float = 0.6
    retention_days: int = 365
    audit_path: str = ".deteccion/audit.jsonl"
    external_fallback: bool = False
    hf_token_env: str = "HF_TOKEN"
    image_dir: str = ""

    def __post_init__(self) -> None:
        _ensure_unit_interval("threshold", self.threshold)
        _ensure_unit_interval("confidence_floor", self.confidence_floor)
        if self.retention_days <= 0:
            raise ValueError("retention_days debe ser mayor que 0")
        if not self.audit_path:
            raise ValueError("audit_path no puede estar vacio")
        if not self.hf_token_env:
            raise ValueError("hf_token_env no puede estar vacio")


@dataclass(frozen=True, slots=True)
class EvaluationOutcome:
    """Resultado de evaluar y persistir, con la linea del registro."""

    evaluation: Evaluation
    audit_line: int
