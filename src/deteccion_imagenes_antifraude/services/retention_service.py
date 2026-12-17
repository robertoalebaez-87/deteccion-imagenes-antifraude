"""Purga de evidencias vencidas sin destruir el historial auditable.

La fila del caso, sus decisiones, notas y eventos se conservan; solo se eliminan
las imagenes (original y heatmap) y se anulan sus rutas. Cada purga queda
registrada como evento ``case.purged``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..domain.clock import to_iso, utc_now
from ..domain.enums import AuditAction
from ..infrastructure.storage import CaseStorage
from ..repositories.case_repository import CaseRepository, PurgeCandidate
from .audit_service import AuditService


@dataclass(frozen=True, slots=True)
class PurgeResult:
    """Resumen de una ejecucion (real o simulada)."""

    applied: bool
    candidates: tuple[PurgeCandidate, ...]
    purged: int


class RetentionService:
    """Aplica la retencion configurada por caso."""

    def __init__(
        self,
        cases: CaseRepository,
        storage: CaseStorage,
        audit: AuditService,
    ) -> None:
        self._cases = cases
        self._storage = storage
        self._audit = audit

    def purge(
        self,
        *,
        now: datetime | None = None,
        apply: bool = False,
        limit: int = 100,
    ) -> PurgeResult:
        """Lista o elimina evidencias vencidas."""
        moment = now or utc_now()
        candidates = tuple(self._cases.purge_candidates(moment, limit=limit))
        if not apply or not candidates:
            return PurgeResult(applied=apply, candidates=candidates, purged=0)

        purged = 0
        for candidate in candidates:
            self._storage.delete(candidate.case_id)
            if not self._cases.mark_purged([candidate.case_id], moment):
                continue
            self._audit.record(
                AuditAction.CASE_PURGED,
                actor_email="sistema",
                actor_name="Sistema",
                case_id=candidate.case_id,
                result="ok",
                description=(
                    "Evidencia purgada por retención "
                    f"({candidate.retention_days} días desde {to_iso(candidate.created_at)})"
                ),
                detail={
                    "purged_at": to_iso(moment),
                    "created_at": to_iso(candidate.created_at),
                    "retention_days": candidate.retention_days,
                    "expires_at": to_iso(candidate.expires_at),
                },
            )
            purged += 1
        return PurgeResult(applied=True, candidates=candidates, purged=purged)
