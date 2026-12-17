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
WATCHLIST_MANAGE = "watchlist:manage"
WEBHOOKS_MANAGE = "webhooks:manage"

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
        WATCHLIST_MANAGE,
        WEBHOOKS_MANAGE,
    }
)

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    # Administracion: gestion completa, incluida la clasificacion y el cierre.
    Role.ADMIN: ALL_PERMISSIONS,
    # Soporte TI: ingesta, creacion y asignacion (solo a analistas), consulta.
    # No cierra casos ni valida decisiones.
    Role.SUPPORT: frozenset(
        {
            ANALYSIS_RUN,
            CASES_READ,
            CASES_ASSIGN,
        }
    ),
    # Supervisión: recibe la escalación, clasifica, cierra y reasigna.
    Role.SUPERVISOR: frozenset(
        {
            CASES_READ,
            CASES_COMMENT,
            CASES_TRANSITION,
            CASES_DECIDE,
            CASES_ASSIGN,
            CASES_CHANGE_RISK,
            REPORTS_GENERATE,
            REPORTS_SEND,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
            WATCHLIST_MANAGE,
        }
    ),
    # Analista: revisa, clasifica, cierra o escala con nota obligatoria.
    Role.ANALYST: frozenset(
        {
            CASES_READ,
            CASES_COMMENT,
            CASES_TRANSITION,
            CASES_ESCALATE,
            CASES_DECIDE,
            REPORTS_GENERATE,
            REPORTS_SEND,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
        }
    ),
    # Auditor: autoridad final; valida (confirma o rechaza) los cierres.
    Role.AUDITOR: frozenset(
        {
            CASES_READ,
            CASES_COMMENT,
            CASES_AUDIT,
            REPORTS_GENERATE,
            AUDIT_READ,
            DASHBOARD_READ,
            EXPORT_RUN,
        }
    ),
}

# Flujo vigente: el caso nace asignado a un analista (in_review).
#   in_review -> escalated | closed      (analista decide o escala)
#   escalated -> closed                 (supervisor decide y cierra)
#   returned  -> escalated | closed     (nueva revisión tras rechazo del auditor)
#   definitive -> in_review             (reapertura, solo administración)
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    # La asignación obligatoria es la que inicia la revisión (pending -> in_review).
    "pending": (),
    "in_review": ("escalated", "closed"),
    "escalated": ("closed",),
    "returned": ("escalated", "closed"),
    # Un cierre espera la validación del auditor (endpoint /validate).
    "closed": (),
    # La reapertura se valida por permiso `cases:reopen` (solo administración).
    "definitive": ("in_review",),
}


def permissions_for(role: Role | str) -> frozenset[str]:
    """Devuelve el conjunto de permisos efectivos de un rol."""
    return ROLE_PERMISSIONS.get(Role(role), frozenset())


def has_permission(role: Role | str, permission: str) -> bool:
    """Indica si un rol posee un permiso concreto."""
    return permission in permissions_for(role)


def can_be_responsible(actor_role: Role, target_role: Role) -> bool:
    """Regla unica de responsables: Soporte TI solo asigna a analistas."""
    if target_role in (Role.AUDITOR, Role.SUPPORT):
        return False
    if actor_role is Role.SUPPORT:
        return target_role is Role.ANALYST
    return True
