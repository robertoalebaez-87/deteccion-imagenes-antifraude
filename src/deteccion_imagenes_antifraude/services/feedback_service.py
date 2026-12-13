"""Registro y validacion de la retroalimentacion del analista."""

from __future__ import annotations

from ..domain.clock import utc_now
from ..domain.enums import AuditAction
from ..domain.errors import NotFoundError, ValidationError
from ..domain.models import User
from ..repositories.case_repository import CaseRepository
from ..repositories.feedback_repository import CaseFeedback, FeedbackRepository
from .audit_service import AuditService

AGREEMENTS = frozenset({"agree", "disagree", "unsure"})
FINAL_LABELS = frozenset({"real", "fake", "inconclusive"})
MIN_DISAGREEMENT_REASON = 8
MAX_REASON = 1000


class FeedbackService:
    """Una respuesta por caso, editable y auditada."""

    def __init__(
        self,
        cases: CaseRepository,
        feedback: FeedbackRepository,
        audit: AuditService,
    ) -> None:
        self._cases = cases
        self._feedback = feedback
        self._audit = audit

    def get(self, case_id: str) -> CaseFeedback | None:
        """Retroalimentacion vigente o None si el caso no tiene."""
        if self._cases.get(case_id) is None:
            raise NotFoundError(f"caso no encontrado: {case_id}")
        return self._feedback.get(case_id)

    def record(
        self,
        case_id: str,
        *,
        agreement: str,
        final_label: str | None,
        reason: str,
        actor: User,
    ) -> CaseFeedback:
        """Guarda o actualiza la retroalimentacion y la audita."""
        if self._cases.get(case_id) is None:
            raise NotFoundError(f"caso no encontrado: {case_id}")
        clean_agreement = (agreement or "").strip().lower()
        if clean_agreement not in AGREEMENTS:
            raise ValidationError("acuerdo invalido: usa agree, disagree o unsure")
        clean_label = (final_label or "").strip().lower() or None
        if clean_label is not None and clean_label not in FINAL_LABELS:
            raise ValidationError("clasificacion final invalida")
        clean_reason = " ".join((reason or "").split())
        if len(clean_reason) > MAX_REASON:
            raise ValidationError(f"el motivo supera {MAX_REASON} caracteres")
        if clean_agreement == "disagree":
            if clean_label is None:
                raise ValidationError("indica tu clasificacion final al discrepar")
            if len(clean_reason) < MIN_DISAGREEMENT_REASON:
                raise ValidationError(
                    f"explica el desacuerdo con al menos {MIN_DISAGREEMENT_REASON} caracteres"
                )

        previous = self._feedback.get(case_id)
        saved = self._feedback.upsert(
            case_id=case_id,
            agreement=clean_agreement,
            final_label=clean_label,
            reason=clean_reason,
            author=actor.email,
            author_name=actor.full_name,
            now=utc_now(),
        )
        self._audit.record(
            AuditAction.CASE_FEEDBACK_RECORDED,
            actor=actor,
            case_id=case_id,
            result=clean_agreement,
            description="Retroalimentacion del analista registrada",
            detail={
                "agreement": clean_agreement,
                "final_label": clean_label,
                "reason": clean_reason,
                "previous": previous.as_dict() if previous else None,
            },
        )
        return saved
