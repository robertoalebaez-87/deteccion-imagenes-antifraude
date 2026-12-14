"""Vinculacion explicita de casos relacionados por decision del analista."""

from __future__ import annotations

from ..domain.clock import utc_now
from ..domain.enums import AuditAction
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..domain.models import User
from ..repositories.case_link_repository import CaseLink, CaseLinkRepository
from ..repositories.case_repository import CaseRepository
from .audit_service import AuditService

MAX_LINKS_PER_CASE = 50
MAX_REASON = 500


class CaseLinkService:
    """Crea y elimina vinculos auditados sin duplicar pares."""

    def __init__(
        self,
        cases: CaseRepository,
        links: CaseLinkRepository,
        audit: AuditService,
    ) -> None:
        self._cases = cases
        self._links = links
        self._audit = audit

    def for_case(self, case_id: str) -> list[CaseLink]:
        self._require_case(case_id)
        return self._links.for_case(case_id)

    def link(
        self,
        case_id: str,
        linked_case_id: str,
        reason: str,
        actor: User,
    ) -> None:
        """Vincula dos casos existentes con un motivo acotado."""
        target = (linked_case_id or "").strip()
        if target == case_id:
            raise ValidationError("no puedes vincular un caso consigo mismo")
        self._require_case(case_id)
        self._require_case(target)
        if self._links.exists_between(case_id, target):
            raise ConflictError("los casos ya estan vinculados")
        if self._links.count_for_case(case_id) >= MAX_LINKS_PER_CASE:
            raise ValidationError(f"maximo {MAX_LINKS_PER_CASE} casos vinculados por caso")
        clean_reason = " ".join((reason or "").split())
        if len(clean_reason) > MAX_REASON:
            raise ValidationError(f"el motivo supera {MAX_REASON} caracteres")
        self._links.create(
            case_id=case_id,
            linked_case_id=target,
            reason=clean_reason,
            author=actor.email,
            author_name=actor.full_name,
            now=utc_now(),
        )
        self._audit.record(
            AuditAction.CASE_LINKED,
            actor=actor,
            case_id=case_id,
            result="ok",
            description=f"Caso vinculado con {target}",
            detail={"linked_case_id": target, "reason": clean_reason},
        )

    def unlink(self, case_id: str, linked_case_id: str, actor: User) -> None:
        """Elimina el vinculo en cualquiera de los dos sentidos."""
        self._require_case(case_id)
        if not self._links.delete(case_id, linked_case_id):
            raise NotFoundError("el vinculo no existe")
        self._audit.record(
            AuditAction.CASE_UNLINKED,
            actor=actor,
            case_id=case_id,
            result="ok",
            description=f"Caso desvinculado de {linked_case_id}",
            detail={"linked_case_id": linked_case_id},
        )

    def _require_case(self, case_id: str) -> None:
        if self._cases.get(case_id) is None:
            raise NotFoundError(f"caso no encontrado: {case_id}")
