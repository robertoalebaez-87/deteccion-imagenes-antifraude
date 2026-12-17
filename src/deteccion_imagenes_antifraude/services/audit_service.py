"""Servicio de trazabilidad auditable."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.clock import utc_now
from ..domain.enums import AuditAction
from ..domain.models import AuditEvent, User
from ..repositories.audit_repository import AuditQuery, AuditRepository


class AuditService:
    """Escribe y consulta el historial inmutable de acciones."""

    def __init__(self, repository: AuditRepository) -> None:
        self._repository = repository

    def record(
        self,
        action: AuditAction,
        *,
        actor: User | None = None,
        actor_email: str | None = None,
        actor_name: str | None = None,
        case_id: str | None = None,
        result: str = "ok",
        description: str = "",
        detail: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        occurred_at: datetime | None = None,
    ) -> int:
        """Registra un evento; devuelve su identificador."""
        email = (actor.email if actor else actor_email) or "sistema"
        name = (actor.full_name if actor else actor_name) or "Sistema"
        return self._repository.add(
            created_at=occurred_at or utc_now(),
            action=action.value,
            action_label=action.label,
            actor=email.strip().lower(),
            actor_name=name,
            case_id=case_id,
            result=result,
            description=description or action.label,
            detail=detail,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    def list(self, query: AuditQuery) -> tuple[list[AuditEvent], int]:
        return self._repository.list(query)

    def for_case(self, case_id: str) -> list[AuditEvent]:
        return self._repository.for_case(case_id)

    def max_id(self) -> int:
        """Ultimo evento registrado (cursor para integraciones)."""
        return self._repository.max_id()

    def stream_since(self, since_id: int, limit: int = 200) -> list[AuditEvent]:
        """Eventos posteriores a un id, para integraciones SIEM."""
        return self._repository.stream_since(since_id, limit)

    def actions(self) -> list[tuple[str, str]]:
        return self._repository.actions()

    def verify(self) -> tuple[bool, int | None]:
        """Verifica la cadena de hashes del historial auditable."""
        return self._repository.verify_chain()
