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

READ_ONLY: frozenset[str] = frozenset({CASES_READ, AUDIT_READ, DASHBOARD_READ})

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ADMIN: ALL_PERMISSIONS,
    Role.SUPERVISOR: frozenset(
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
        }
    ),
    Role.ANALYST: frozenset(
        {
            ANALYSIS_RUN,
            CASES_READ,
            CASES_COMMENT,
            CASES_TRANSITION,
            CASES_AUDIT,
            REPORTS_GENERATE,
            REPORTS_SEND,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
        }
    ),
    Role.AUDITOR: READ_ONLY | {REPORTS_GENERATE},
}

# Transiciones permitidas por estado destino. La autorizacion fina por rol se
# valida ademas en `CaseService.transition`.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("in_review",),
    "in_review": ("audit", "escalated", "confirmed_fraud", "discarded"),
    "audit": ("in_review", "escalated", "confirmed_fraud", "discarded"),
    "escalated": ("audit", "confirmed_fraud", "discarded", "in_review"),
    # Reapertura: un caso cerrado vuelve a revision humana.
    "confirmed_fraud": ("in_review",),
    "discarded": ("in_review",),
}

# El analista puede iniciar la revision, devolver un caso escalado a revision y
# solicitar auditoria cuando duda de la imagen; escalar, decidir y reabrir son
# actos de supervision.
ANALYST_TRANSITIONS: frozenset[str] = frozenset({"in_review", "audit"})


def permissions_for(role: Role | str) -> frozenset[str]:
    """Devuelve el conjunto de permisos efectivos de un rol."""
    return ROLE_PERMISSIONS.get(Role(role), frozenset())


def has_permission(role: Role | str, permission: str) -> bool:
    """Indica si un rol posee un permiso concreto."""
    return permission in permissions_for(role)
