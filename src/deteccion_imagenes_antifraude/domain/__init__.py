"""Capa de dominio de la plataforma antifraude."""

from __future__ import annotations

from .detection import DetectionContext, DetectionRegistry, DetectionSignal
from .enums import AuditAction, CaseResult, CaseStatus, DetectionStatus, RiskLevel, Role
from .errors import (
    AuthenticationError,
    ConflictError,
    DeliveryError,
    NotFoundError,
    PermissionDeniedError,
    PlatformError,
    RateLimitError,
    StorageError,
    ValidationError,
)
from .models import AuditEvent, Case, CaseNote, User

__all__ = [
    "AuditAction",
    "AuditEvent",
    "AuthenticationError",
    "Case",
    "CaseNote",
    "CaseResult",
    "CaseStatus",
    "ConflictError",
    "DeliveryError",
    "DetectionContext",
    "DetectionRegistry",
    "DetectionSignal",
    "DetectionStatus",
    "NotFoundError",
    "PermissionDeniedError",
    "PlatformError",
    "RateLimitError",
    "RiskLevel",
    "Role",
    "StorageError",
    "User",
    "ValidationError",
]
