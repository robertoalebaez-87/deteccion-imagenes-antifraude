"""Matriz de permisos por rol.

Un unico punto de verdad para autorizacion. La API y la interfaz consumen
estos permisos, de modo que ocultar un boton y bloquear un endpoint nunca se
desincronizan.
"""

from __future__ import annotations

from .enums import Role

# Permisos atomicos
ANALYSIS_RUN = "analysis:run"
CASES_READ = "cases:read"
CASES_COMMENT = "cases:comment"
CASES_TRANSITION = "cases:transition"
CASES_ESCALATE = "cases:escalate"
CASES_DECIDE = "cases:decide"
CASES_AUDIT = "cases:audit"
CASES_REOPEN = "cases:reopen"
CASES_ASSIGN = "cases:assign"
CASES_CHANGE_RISK = "cases:change_risk"
REPORTS_GENERATE = "reports:generate"
REPORTS_SEND = "reports:send"
AUDIT_READ = "audit:read"
DASHBOARD_READ = "dashboard:read"
EXPORT_RUN = "export:run"
USERS_MANAGE = "users:manage"

ALL_PERMISSIONS: frozenset[str] = frozenset(
    {
        ANALYSIS_RUN,
        CASES_READ,
        CASES_COMMENT,
        CASES_TRANSITION,
        CASES_ESCALATE,
        CASES_DECIDE,
        CASES_AUDIT,
        CASES_REOPEN,
        CASES_ASSIGN,
        CASES_CHANGE_RISK,
        REPORTS_GENERATE,
        REPORTS_SEND,
        AUDIT_READ,
        DASHBOARD_READ,
        EXPORT_RUN,
        USERS_MANAGE,
    }
)

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ADMIN: ALL_PERMISSIONS,
    Role.SUPERVISOR: frozenset(
        {
            ANALYSIS_RUN,
            CASES_READ,
            CASES_COMMENT,
            CASES_TRANSITION,
            CASES_ESCALATE,
            CASES_AUDIT,
            CASES_ASSIGN,
            CASES_CHANGE_RISK,
            REPORTS_GENERATE,
            REPORTS_SEND,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
        }
    ),
    Role.ANALYST: frozenset(
        {
            ANALYSIS_RUN,
            CASES_READ,
            CASES_COMMENT,
            CASES_TRANSITION,
            CASES_ESCALATE,
            CASES_ASSIGN,
            REPORTS_GENERATE,
            REPORTS_SEND,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
        }
    ),
    Role.AUDITOR: frozenset(
        {
            CASES_READ,
            CASES_COMMENT,
            CASES_TRANSITION,
            CASES_DECIDE,
            REPORTS_GENERATE,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
        }
    ),
}

# Cadena de revision: analista (nivel 1) -> supervisor (nivel 2) -> auditor
# (nivel 3). El auditor es la ultima instancia y quien cierra el caso.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    # La asignacion obligatoria es la que inicia la revision (pending -> in_review).
    "pending": (),
    # El analista solo escala al supervisor; el supervisor solo escala a auditoria.
    "in_review": ("escalated",),
    "escalated": ("audit",),
    "audit": ("confirmed_fraud", "discarded"),
    # Reapertura: solo administracion devuelve un caso cerrado a revision.
    "confirmed_fraud": ("in_review",),
    "discarded": ("in_review",),
}


def permissions_for(role: Role | str) -> frozenset[str]:
    """Devuelve el conjunto de permisos efectivos de un rol."""
    return ROLE_PERMISSIONS.get(Role(role), frozenset())


def has_permission(role: Role | str, permission: str) -> bool:
    """Indica si un rol posee un permiso concreto."""
    return permission in permissions_for(role)
