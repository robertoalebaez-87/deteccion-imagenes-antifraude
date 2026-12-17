"""Enumeraciones del dominio antifraude."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """Rol funcional dentro de la plataforma."""

    ADMIN = "admin"
    SUPPORT = "support"
    SUPERVISOR = "supervisor"
    ANALYST = "analyst"
    AUDITOR = "auditor"

    @property
    def label(self) -> str:
        return _ROLE_LABELS[self]

    @property
    def level(self) -> int:
        """Nivel en la cadena de revision (0 si el rol no revisa casos)."""
        return _ROLE_LEVELS[self]


class CaseStatus(StrEnum):
    """Ciclo de vida de un caso antifraude.

    Flujo vigente: analista -> supervisor -> validacion del auditor.
    El cierre siempre queda pendiente de validacion del auditor (`closed`);
    solo su confirmacion produce el cierre definitivo (`definitive`) y su
    rechazo devuelve el caso a revision (`returned`).
    """

    PENDING = "pending"
    IN_REVIEW = "in_review"
    ESCALATED = "escalated"
    CLOSED = "closed"
    DEFINITIVE = "definitive"
    RETURNED = "returned"

    @property
    def label(self) -> str:
        return _STATUS_LABELS[self]

    @property
    def is_closed(self) -> bool:
        """Cerrado para operar: incluye el cierre pendiente de validacion."""
        return self in (CaseStatus.CLOSED, CaseStatus.DEFINITIVE)

    @property
    def is_definitive(self) -> bool:
        return self is CaseStatus.DEFINITIVE

    @property
    def awaits_validation(self) -> bool:
        return self is CaseStatus.CLOSED

    @property
    def review_level(self) -> int:
        """Nivel de revision responsable del estado (0 si ya es definitivo)."""
        return _STATUS_LEVELS[self]

    @property
    def review_level_label(self) -> str:
        return _STATUS_LEVEL_LABELS[self]


class AuditValidation(StrEnum):
    """Resultado de la validacion final del auditor sobre un cierre."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"

    @property
    def label(self) -> str:
        return _VALIDATION_LABELS[self]


class EvidenceSource(StrEnum):
    """Origen de la evidencia cargada al caso."""

    LOCAL = "local"
    URL = "url"

    @property
    def label(self) -> str:
        return _EVIDENCE_SOURCE_LABELS[self]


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
    CASE_ESCALATED = "case.escalated"
    CASE_CLOSED = "case.closed"
    CASE_VALIDATED = "case.validated"
    CASE_RETURNED = "case.returned"
    CASE_REOPENED = "case.reopened"
    # Heredados: se conservan para leer el historial anterior al flujo vigente.
    CASE_AUDIT_REQUESTED = "case.audit_requested"
    CASE_CONFIRMED = "case.confirmed_fraud"
    CASE_DISCARDED = "case.discarded"
    CASE_RISK_CHANGED = "case.risk_changed"
    CASE_ASSIGNED = "case.assigned"
    CASE_NOTE_ADDED = "case.note_added"
    CASE_NOTE_EDITED = "case.note_edited"
    CASE_PURGED = "case.purged"
    CASE_FEEDBACK_RECORDED = "case.feedback_recorded"
    WATCHLIST_CREATED = "watchlist.created"
    WATCHLIST_UPDATED = "watchlist.updated"
    WATCHLIST_DELETED = "watchlist.deleted"
    CASE_LINKED = "case.linked"
    CASE_UNLINKED = "case.unlinked"
    WEBHOOK_CREATED = "webhook.created"
    WEBHOOK_UPDATED = "webhook.updated"
    WEBHOOK_DELETED = "webhook.deleted"
    REPORT_GENERATED = "report.generated"
    REPORT_SENT = "report.sent"
    ANALYSIS_COMPLETED = "analysis.completed"
    USER_CREATED = "user.created"
    USER_UPDATED = "user.updated"
    USER_PASSWORD_CHANGED = "user.password_changed"
    AUTH_LOGIN = "auth.login"
    AUTH_LOGIN_FAILED = "auth.login_failed"
    AUTH_LOGOUT = "auth.logout"
    MFA_ENABLED = "auth.mfa_enabled"
    MFA_DISABLED = "auth.mfa_disabled"

    @property
    def label(self) -> str:
        return _ACTION_LABELS[self]


_ROLE_LABELS = {
    Role.ADMIN: "Administrador",
    Role.SUPPORT: "Soporte TI",
    Role.SUPERVISOR: "Supervisor",
    Role.ANALYST: "Analista",
    Role.AUDITOR: "Auditor",
}

_ROLE_LEVELS = {
    Role.ADMIN: 0,
    Role.SUPPORT: 0,
    Role.ANALYST: 1,
    Role.SUPERVISOR: 2,
    Role.AUDITOR: 3,
}

_STATUS_LABELS = {
    CaseStatus.PENDING: "Pendiente de asignación",
    CaseStatus.IN_REVIEW: "En análisis · analista",
    CaseStatus.ESCALATED: "Escalado a supervisor",
    CaseStatus.CLOSED: "Cerrado · pendiente de auditoría",
    CaseStatus.DEFINITIVE: "Cierre definitivo",
    CaseStatus.RETURNED: "Devuelto para revisión",
}

_STATUS_LEVELS = {
    CaseStatus.PENDING: 1,
    CaseStatus.IN_REVIEW: 1,
    CaseStatus.ESCALATED: 2,
    CaseStatus.CLOSED: 3,
    CaseStatus.RETURNED: 1,
    CaseStatus.DEFINITIVE: 0,
}

_STATUS_LEVEL_LABELS = {
    CaseStatus.PENDING: "Nivel 1 · Analista",
    CaseStatus.IN_REVIEW: "Nivel 1 · Analista",
    CaseStatus.ESCALATED: "Nivel 2 · Supervisor",
    CaseStatus.CLOSED: "Validación final · Auditor",
    CaseStatus.RETURNED: "Nivel 1 · Analista",
    CaseStatus.DEFINITIVE: "Cierre definitivo",
}

_VALIDATION_LABELS = {
    AuditValidation.PENDING: "Pendiente de validación",
    AuditValidation.CONFIRMED: "Confirmada por auditoría",
    AuditValidation.REJECTED: "Rechazada por auditoría",
}

_EVIDENCE_SOURCE_LABELS = {
    EvidenceSource.LOCAL: "Archivo local",
    EvidenceSource.URL: "URL externa",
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
    AuditAction.CASE_ESCALATED: "Caso escalado a supervisor",
    AuditAction.CASE_CLOSED: "Caso cerrado · pendiente de auditoría",
    AuditAction.CASE_VALIDATED: "Cierre confirmado por auditoría",
    AuditAction.CASE_RETURNED: "Caso devuelto por auditoría",
    AuditAction.CASE_REOPENED: "Caso reabierto",
    # Heredados: etiquetas del historial previo al flujo vigente.
    AuditAction.CASE_AUDIT_REQUESTED: "Caso escalado a auditoría (heredado)",
    AuditAction.CASE_CONFIRMED: "Fraude confirmado por auditoría (heredado)",
    AuditAction.CASE_DISCARDED: "Caso descartado por auditoría (heredado)",
    AuditAction.CASE_RISK_CHANGED: "Prioridad modificada",
    AuditAction.CASE_ASSIGNED: "Caso asignado",
    AuditAction.CASE_NOTE_ADDED: "Observación agregada",
    AuditAction.CASE_NOTE_EDITED: "Observación editada",
    AuditAction.CASE_PURGED: "Evidencia purgada por retención",
    AuditAction.CASE_FEEDBACK_RECORDED: "Retroalimentación del analista",
    AuditAction.WATCHLIST_CREATED: "Entrada creada en lista de vigilancia",
    AuditAction.WATCHLIST_UPDATED: "Entrada actualizada en lista de vigilancia",
    AuditAction.WATCHLIST_DELETED: "Entrada eliminada de lista de vigilancia",
    AuditAction.CASE_LINKED: "Caso vinculado",
    AuditAction.CASE_UNLINKED: "Caso desvinculado",
    AuditAction.WEBHOOK_CREATED: "Webhook creado",
    AuditAction.WEBHOOK_UPDATED: "Webhook actualizado",
    AuditAction.WEBHOOK_DELETED: "Webhook eliminado",
    AuditAction.REPORT_GENERATED: "Reporte generado",
    AuditAction.REPORT_SENT: "Reporte enviado",
    AuditAction.ANALYSIS_COMPLETED: "Análisis completado",
    AuditAction.USER_CREATED: "Usuario creado",
    AuditAction.USER_UPDATED: "Usuario actualizado",
    AuditAction.USER_PASSWORD_CHANGED: "Contraseña cambiada",
    AuditAction.AUTH_LOGIN: "Inicio de sesión",
    AuditAction.AUTH_LOGIN_FAILED: "Intento de acceso fallido",
    AuditAction.AUTH_LOGOUT: "Cierre de sesión",
    AuditAction.MFA_ENABLED: "Autenticación en dos pasos activada",
    AuditAction.MFA_DISABLED: "Autenticación en dos pasos desactivada",
}
