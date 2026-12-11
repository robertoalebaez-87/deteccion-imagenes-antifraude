"""Modelos de dominio de la plataforma antifraude.

Son estructuras inmutables y agnosticas de la persistencia. Los repositorios
las reconstruyen desde SQLite y los DTOs de la API las exponen al cliente.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .clock import to_iso
from .enums import CaseResult, CaseStatus, RiskLevel, Role


@dataclass(frozen=True, slots=True)
class User:
    """Usuario autenticado de la plataforma."""

    id: str
    email: str
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None
    must_change_password: bool = False

    def as_public_dict(self) -> dict[str, Any]:
        """Representacion segura (sin hash de contrasena) para la API."""
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role.value,
            "role_label": self.role.label,
            "is_active": self.is_active,
            "created_at": to_iso(self.created_at),
            "last_login_at": to_iso(self.last_login_at),
            "must_change_password": self.must_change_password,
        }


@dataclass(frozen=True, slots=True)
class CaseNote:
    """Observacion de un analista sobre un caso."""

    id: int
    case_id: str
    author: str
    author_name: str
    note: str
    created_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "case_id": self.case_id,
            "author": self.author,
            "author_name": self.author_name,
            "note": self.note,
            "created_at": to_iso(self.created_at),
        }


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """Evento inmutable del historial auditable."""

    id: int
    created_at: datetime
    action: str
    action_label: str
    actor: str
    actor_name: str
    case_id: str | None
    result: str
    description: str
    detail: dict[str, Any] = field(default_factory=dict)
    ip_address: str | None = None
    user_agent: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "created_at": to_iso(self.created_at),
            "action": self.action,
            "action_label": self.action_label,
            "actor": self.actor,
            "actor_name": self.actor_name,
            "case_id": self.case_id,
            "result": self.result,
            "description": self.description,
            "detail": self.detail,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
        }


@dataclass(frozen=True, slots=True)
class Case:
    """Caso antifraude con su resultado, evidencia y trazabilidad."""

    id: str
    created_at: datetime
    updated_at: datetime
    status: CaseStatus
    risk_level: RiskLevel
    result: CaseResult
    score: float
    threshold: float
    image_hash: str
    image_filename: str
    image_format: str
    image_size_bytes: int
    image_width: int
    image_height: int
    model_version: str
    source: str
    low_confidence: bool
    recommendation: str
    audit_line: int
    retention_days: int
    created_by: str
    created_by_name: str
    assigned_to: str | None = None
    assigned_to_name: str | None = None
    latency_ms: float | None = None
    resolution: str | None = None
    closed_at: datetime | None = None
    closed_by: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    detections: dict[str, Any] = field(default_factory=dict)
    explanation: dict[str, Any] = field(default_factory=dict)
    original_path: str | None = None
    heatmap_path: str | None = None

    @property
    def is_open(self) -> bool:
        return not self.status.is_closed

    @property
    def score_percent(self) -> float:
        return round(self.score * 100, 1)

    def as_summary(self) -> dict[str, Any]:
        """DTO plano para tablas y tarjetas."""
        return {
            "id": self.id,
            "created_at": to_iso(self.created_at),
            "updated_at": to_iso(self.updated_at),
            "status": self.status.value,
            "status_label": self.status.label,
            "risk_level": self.risk_level.value,
            "risk_label": self.risk_level.label,
            "result": self.result.value,
            "result_label": self.result.label,
            "score": round(self.score, 4),
            "score_percent": self.score_percent,
            "threshold": round(self.threshold, 4),
            "image_filename": self.image_filename,
            "image_format": self.image_format,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "model_version": self.model_version,
            "source": self.source,
            "low_confidence": self.low_confidence,
            "assigned_to": self.assigned_to,
            "assigned_to_name": self.assigned_to_name,
            "review_level": self.status.review_level,
            "review_level_label": self.status.review_level_label,
            "created_by": self.created_by,
            "created_by_name": self.created_by_name,
            "is_open": self.is_open,
        }

    def as_detail(self) -> dict[str, Any]:
        """DTO completo para la vista de caso."""
        return {
            **self.as_summary(),
            "image_hash": self.image_hash,
            "image_size_bytes": self.image_size_bytes,
            "recommendation": self.recommendation,
            "audit_line": self.audit_line,
            "retention_days": self.retention_days,
            "latency_ms": self.latency_ms,
            "resolution": self.resolution,
            "closed_at": to_iso(self.closed_at),
            "closed_by": self.closed_by,
            "metadata": self.metadata,
            "detections": self.detections,
            "explanation": self.explanation,
            "has_original": bool(self.original_path),
            "has_heatmap": bool(self.heatmap_path),
        }
