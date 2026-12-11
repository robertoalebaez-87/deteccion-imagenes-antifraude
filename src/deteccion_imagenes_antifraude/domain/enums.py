"""Enumeraciones del dominio antifraude."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """Rol funcional dentro de la plataforma."""

    ADMIN = "admin"
    SUPERVISOR = "supervisor"
    ANALYST = "analyst"
    AUDITOR = "auditor"

    @property
    def label(self) -> str:
        return _ROLE_LABELS[self]

    @property
    def level(self) -> int:
        """Nivel en la cadena de revision: 1 analista, 2 supervisor, 3 auditor."""
        return _ROLE_LEVELS[self]


class CaseStatus(StrEnum):
    """Ciclo de vida de un caso antifraude."""

    PENDING = "pending"
    IN_REVIEW = "in_review"
    AUDIT = "audit"
    ESCALATED = "escalated"
    CONFIRMED_FRAUD = "confirmed_fraud"
    DISCARDED = "discarded"

    @property
    def label(self) -> str:
        return _STATUS_LABELS[self]

    @property
    def is_closed(self) -> bool:
        return self in (CaseStatus.CONFIRMED_FRAUD, CaseStatus.DISCARDED)

    @property
    def review_level(self) -> int:
        """Nivel de revision responsable del estado (0 si el caso esta cerrado)."""
        return _STATUS_LEVELS[self]

    @property
    def review_level_label(self) -> str:
        return _STATUS_LEVEL_LABELS[self]


class RiskLevel(StrEnum):
    """Prioridad de revision derivada del score (semaforo de riesgo)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def label(self) -> str:
        return _RISK_LABELS[self]


class CaseResult(StrEnum):
    """Resultado del modelo para una imagen."""

    REAL = "real"
    FAKE = "fake"

    @property
    def label(self) -> str:
        return "Real" if self is CaseResult.REAL else "Fake"


class DetectionStatus(StrEnum):
    """Estado de un detector de alteraciones."""

    DETECTED = "detected"
    SUSPICIOUS = "suspicious"
    INCONCLUSIVE = "inconclusive"
    NOT_DETECTED = "not_detected"
    NOT_AVAILABLE = "not_available"
    NOT_APPLICABLE = "not_applicable"

    @property
    def label(self) -> str:
        return _DETECTION_LABELS[self]

    @property
    def is_alarming(self) -> bool:
        return self in (DetectionStatus.DETECTED, DetectionStatus.SUSPICIOUS)


class AuditAction(StrEnum):
    """Acciones registradas en el historial auditable."""

    CASE_CREATED = "case.created"
    CASE_STATUS_CHANGED = "case.status_changed"
    CASE_REVIEW_STARTED = "case.review_started"
    CASE_AUDIT_REQUESTED = "case.audit_requested"
    CASE_REOPENED = "case.reopened"
    CASE_ESCALATED = "case.escalated"
    CASE_CONFIRMED = "case.confirmed_fraud"
    CASE_DISCARDED = "case.discarded"
    CASE_RISK_CHANGED = "case.risk_changed"
    CASE_ASSIGNED = "case.assigned"
    CASE_NOTE_ADDED = "case.note_added"
    REPORT_GENERATED = "report.generated"
    REPORT_SENT = "report.sent"
    ANALYSIS_COMPLETED = "analysis.completed"
    USER_CREATED = "user.created"
    USER_UPDATED = "user.updated"
    USER_PASSWORD_CHANGED = "user.password_changed"
    AUTH_LOGIN = "auth.login"
    AUTH_LOGIN_FAILED = "auth.login_failed"
    AUTH_LOGOUT = "auth.logout"

    @property
    def label(self) -> str:
        return _ACTION_LABELS[self]


_ROLE_LABELS = {
    Role.ADMIN: "Administrador",
    Role.SUPERVISOR: "Supervisor",
    Role.ANALYST: "Analista",
    Role.AUDITOR: "Auditor",
}

_ROLE_LEVELS = {
    Role.ADMIN: 0,
    Role.ANALYST: 1,
    Role.SUPERVISOR: 2,
    Role.AUDITOR: 3,
}

_STATUS_LABELS = {
    CaseStatus.PENDING: "Pendiente de asignación",
    CaseStatus.IN_REVIEW: "En revisión · analista",
    CaseStatus.AUDIT: "En auditoría",
    CaseStatus.ESCALATED: "En supervisión",
    CaseStatus.CONFIRMED_FRAUD: "Confirmado fraude",
    CaseStatus.DISCARDED: "Descartado",
}

_STATUS_LEVELS = {
    CaseStatus.PENDING: 1,
    CaseStatus.IN_REVIEW: 1,
    CaseStatus.ESCALATED: 2,
    CaseStatus.AUDIT: 3,
    CaseStatus.CONFIRMED_FRAUD: 0,
    CaseStatus.DISCARDED: 0,
}

_STATUS_LEVEL_LABELS = {
    CaseStatus.PENDING: "Nivel 1 · Analista",
    CaseStatus.IN_REVIEW: "Nivel 1 · Analista",
    CaseStatus.ESCALATED: "Nivel 2 · Supervisor",
    CaseStatus.AUDIT: "Nivel 3 · Auditor",
    CaseStatus.CONFIRMED_FRAUD: "Cerrado por auditoría",
    CaseStatus.DISCARDED: "Cerrado por auditoría",
}

_RISK_LABELS = {
    RiskLevel.LOW: "Bajo",
    RiskLevel.MEDIUM: "Medio",
    RiskLevel.HIGH: "Alto",
    RiskLevel.CRITICAL: "Crítico",
}

_DETECTION_LABELS = {
    DetectionStatus.DETECTED: "Detectado",
    DetectionStatus.SUSPICIOUS: "Sospechoso",
    DetectionStatus.INCONCLUSIVE: "Inconcluso",
    DetectionStatus.NOT_DETECTED: "No detectado",
    DetectionStatus.NOT_AVAILABLE: "No disponible",
    DetectionStatus.NOT_APPLICABLE: "No aplica",
}

_ACTION_LABELS = {
    AuditAction.CASE_CREATED: "Caso creado",
    AuditAction.CASE_STATUS_CHANGED: "Estado modificado",
    AuditAction.CASE_REVIEW_STARTED: "Caso revisado",
    AuditAction.CASE_AUDIT_REQUESTED: "Caso escalado a auditoría",
    AuditAction.CASE_REOPENED: "Caso reabierto",
    AuditAction.CASE_ESCALATED: "Caso escalado a supervisión",
    AuditAction.CASE_CONFIRMED: "Fraude confirmado por auditoría",
    AuditAction.CASE_DISCARDED: "Caso descartado por auditoría",
    AuditAction.CASE_RISK_CHANGED: "Prioridad modificada",
    AuditAction.CASE_ASSIGNED: "Caso asignado",
    AuditAction.CASE_NOTE_ADDED: "Observación agregada",
    AuditAction.REPORT_GENERATED: "Reporte generado",
    AuditAction.REPORT_SENT: "Reporte enviado",
    AuditAction.ANALYSIS_COMPLETED: "Análisis completado",
    AuditAction.USER_CREATED: "Usuario creado",
    AuditAction.USER_UPDATED: "Usuario actualizado",
    AuditAction.USER_PASSWORD_CHANGED: "Contraseña cambiada",
    AuditAction.AUTH_LOGIN: "Inicio de sesión",
    AuditAction.AUTH_LOGIN_FAILED: "Intento de acceso fallido",
    AuditAction.AUTH_LOGOUT: "Cierre de sesión",
}
