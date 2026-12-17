"""Reglas de negocio de los casos antifraude.

Flujo vigente de revision:

    in_review  (analista)  -> escalated (supervisor) | closed
    escalated  (supervisor) -> closed
    returned   (auditor rechaza) -> escalated | closed
    closed     (pendiente de validacion del auditor) -> definitive | returned
    definitive -> in_review (reapertura, solo administracion)

Cada decision humana (Real/Fake) y cada validacion del auditor quedan en el
historial auditable con actor, fecha y motivo.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..domain.clock import to_iso, utc_now
from ..domain.enums import AuditAction, AuditValidation, CaseResult, CaseStatus, RiskLevel, Role
from ..domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    PlatformError,
    ValidationError,
)
from ..domain.models import AuditEvent, Case, CaseNote, User
from ..domain.permissions import (
    ALLOWED_TRANSITIONS,
    CASES_AUDIT,
    CASES_REOPEN,
    can_be_responsible,
    has_permission,
)
from ..perceptual import similarity
from ..repositories.case_repository import CaseQuery, CaseRepository
from ..repositories.user_repository import UserRepository
from .audit_service import AuditService

MIN_REASON_LENGTH = 8
MAX_NOTE_LENGTH = 2000
SIMILARITY_THRESHOLD = 0.9
SIMILAR_LIMIT = 5
MAX_SIMILAR_LIMIT = 20
MAX_BULK_CASES = 50


class CaseService:
    """Ciclo de vida, clasificacion, validacion y observaciones de casos."""

    def __init__(
        self,
        repository: CaseRepository,
        users: UserRepository,
        audit: AuditService,
    ) -> None:
        self._repository = repository
        self._users = users
        self._audit = audit

    def create(self, case: Case) -> Case:
        """Persiste un caso nuevo y registra su creacion."""
        if self._repository.exists(case.id):
            raise ConflictError(f"el caso {case.id} ya existe")
        self._repository.create(case)
        self._audit.record(
            AuditAction.CASE_CREATED,
            actor_email=case.created_by,
            actor_name=case.created_by_name,
            case_id=case.id,
            result=case.result.value,
            description=(
                f"Caso creado con score {case.score:.2f} y riesgo {case.risk_level.label.lower()}"
            ),
            detail={
                "score": case.score,
                "threshold": case.threshold,
                "risk_level": case.risk_level.value,
                "result": case.result.value,
                "model_version": case.model_version,
                "image_hash": case.image_hash,
                "perceptual_hash": case.perceptual_hash,
                "audit_line": case.audit_line,
                "evidence_source": case.evidence_source.value,
                "source_url": case.source_url,
                "downloaded_at": to_iso(case.downloaded_at),
            },
        )
        if case.assigned_to:
            # La asignacion es obligatoria: el caso nace con responsable y
            # revision iniciada, y ese hecho queda auditado.
            self._audit.record(
                AuditAction.CASE_ASSIGNED,
                actor_email=case.created_by,
                actor_name=case.created_by_name,
                case_id=case.id,
                result="ok",
                description=(
                    f"Caso asignado a {case.assigned_to_name or case.assigned_to}; "
                    "revision iniciada"
                ),
                detail={
                    "from": None,
                    "to": case.assigned_to,
                    "review_started": True,
                },
            )
        return case

    def get(self, case_id: str) -> Case:
        case = self._repository.get(case_id)
        if case is None:
            raise NotFoundError(f"caso no encontrado: {case_id}")
        return case

    def list(self, query: CaseQuery) -> tuple[list[Case], int]:
        return self._repository.list(query)

    def recent(self, limit: int = 8) -> list[Case]:
        return self._repository.recent(limit)

    def notes(self, case_id: str) -> list[CaseNote]:
        self.get(case_id)
        return self._repository.notes(case_id)

    def history(self, case_id: str) -> list[AuditEvent]:
        self.get(case_id)
        return self._audit.for_case(case_id)

    def similar_cases(
        self,
        case_id: str,
        *,
        threshold: float = SIMILARITY_THRESHOLD,
        limit: int = SIMILAR_LIMIT,
    ) -> list[dict[str, Any]]:
        """Casos visualmente parecidos segun la distancia de Hamming del pHash.

        Una sola consulta trae las huellas candidatas (sin N+1) y la
        comparacion se hace en memoria. La similitud es una senal de
        priorizacion: no prueba reutilizacion ni fraude.
        """
        case = self.get(case_id)
        if not case.perceptual_hash:
            return []
        threshold = max(0.0, min(1.0, threshold))
        limit = max(1, min(limit, MAX_SIMILAR_LIMIT))
        scored = [
            (similarity(case.perceptual_hash, candidate.perceptual_hash), candidate)
            for candidate in self._repository.hash_candidates(case_id)
        ]
        ranked = sorted(
            (item for item in scored if item[0] >= threshold),
            key=lambda item: (-item[0], -item[1].created_at.timestamp()),
        )
        return [
            {
                "case_id": candidate.case_id,
                "created_at": to_iso(candidate.created_at),
                "assigned_to_name": candidate.assigned_to_name,
                "status": candidate.status,
                "status_label": CaseStatus(candidate.status).label,
                "result": candidate.result,
                "result_label": CaseResult(candidate.result).label,
                "decision": candidate.decision,
                "decision_label": (
                    CaseResult(candidate.decision).label if candidate.decision else None
                ),
                "similarity": round(score * 100, 1),
            }
            for score, candidate in ranked[:limit]
        ]

    # ------------------------------------------------------------ acciones
    def transition(
        self,
        case_id: str,
        target: str,
        actor: User,
        *,
        reason: str = "",
        decision: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Case:
        """Aplica una transicion valida del flujo con permisos por rol."""
        case = self.get(case_id)
        try:
            new_status = CaseStatus(target)
        except ValueError as exc:
            raise ValidationError(f"estado invalido: {target}") from exc
        if new_status is case.status:
            raise ConflictError("el caso ya esta en ese estado")
        allowed = ALLOWED_TRANSITIONS.get(case.status.value, ())
        if new_status.value not in allowed:
            raise ConflictError(
                f"transicion no permitida: {case.status.label} -> {new_status.label}"
            )
        clean_reason = " ".join(reason.split())
        if len(clean_reason) > MAX_NOTE_LENGTH:
            raise ValidationError(f"la observacion supera {MAX_NOTE_LENGTH} caracteres")

        if new_status is CaseStatus.IN_REVIEW:
            return self._reopen(case, actor, clean_reason, ip_address, user_agent)
        if new_status is CaseStatus.ESCALATED:
            return self._escalate(case, actor, clean_reason, decision, ip_address, user_agent)
        if new_status is CaseStatus.CLOSED:
            return self._close(case, actor, clean_reason, decision, ip_address, user_agent)
        raise PermissionDeniedError("el rol no puede modificar casos")  # pragma: no cover

    def validate(
        self,
        case_id: str,
        actor: User,
        *,
        confirmed: bool,
        reason: str = "",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Case:
        """Validacion final del auditor: confirma el cierre o lo devuelve."""
        if not has_permission(actor.role, CASES_AUDIT):
            raise PermissionDeniedError("solo auditoria valida el cierre de un caso")
        case = self.get(case_id)
        if case.status is not CaseStatus.CLOSED:
            raise ConflictError("solo se valida un caso cerrado y pendiente de auditoria")
        clean_reason = " ".join(reason.split())
        if len(clean_reason) > MAX_NOTE_LENGTH:
            raise ValidationError(f"la observacion supera {MAX_NOTE_LENGTH} caracteres")
        if not confirmed and len(clean_reason) < MIN_REASON_LENGTH:
            raise ValidationError(
                "para no confirmar la decision debes registrar el motivo del rechazo "
                f"(minimo {MIN_REASON_LENGTH} caracteres)"
            )

        now = utc_now()
        if confirmed:
            updated = self._repository.update_workflow(
                case_id,
                status=CaseStatus.DEFINITIVE,
                updated_at=now,
                audit_validation=AuditValidation.CONFIRMED,
                audit_validated_by=actor.email,
                audit_validated_by_name=actor.full_name,
                audit_validated_at=now,
                audit_validation_note=clean_reason or None,
            )
            if updated is None:  # pragma: no cover - defensa
                raise NotFoundError(f"caso no encontrado: {case_id}")
            if clean_reason:
                self._repository.add_note(
                    case_id=case_id,
                    author=actor.email,
                    author_name=actor.full_name,
                    note=f"Validacion del auditor: decision confirmada. {clean_reason}",
                    created_at=now,
                )
            self._audit.record(
                AuditAction.CASE_VALIDATED,
                actor=actor,
                case_id=case_id,
                result="confirmed",
                description=("Decision confirmada por auditoria: cierre definitivo del caso"),
                detail={
                    "decision": case.decision.value if case.decision else None,
                    "closed_by": case.closed_by,
                    "reason": clean_reason,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
            return updated

        updated = self._repository.update_workflow(
            case_id,
            status=CaseStatus.RETURNED,
            updated_at=now,
            resolution=None,
            closed_at=None,
            closed_by=None,
            closed_by_role=None,
            decision=None,
            decision_by=None,
            decision_by_name=None,
            decision_at=None,
            audit_validation=AuditValidation.REJECTED,
            audit_validated_by=actor.email,
            audit_validated_by_name=actor.full_name,
            audit_validated_at=now,
            audit_validation_note=clean_reason,
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case_id}")
        note = self._repository.add_note(
            case_id=case_id,
            author=actor.email,
            author_name=actor.full_name,
            note=f"Devuelto por auditoria: {clean_reason}",
            created_at=now,
        )
        self._audit.record(
            AuditAction.CASE_RETURNED,
            actor=actor,
            case_id=case_id,
            result="rejected",
            description="Caso devuelto para revision por auditoria",
            detail={
                "rejected_decision": case.decision.value if case.decision else None,
                "previously_closed_by": case.closed_by,
                "reason": clean_reason,
                "note_id": note.id,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def change_risk(
        self,
        case_id: str,
        risk: str,
        actor: User,
        *,
        reason: str = "",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Case:
        """Ajuste manual de la prioridad de revision (supervision)."""
        if actor.role not in (Role.ADMIN, Role.SUPERVISOR):
            raise PermissionDeniedError("solo supervisores o administradores ajustan el riesgo")
        case = self.get(case_id)
        try:
            new_risk = RiskLevel(risk)
        except ValueError as exc:
            raise ValidationError(f"riesgo invalido: {risk}") from exc
        if new_risk is case.risk_level:
            raise ConflictError("el caso ya tiene ese nivel de riesgo")
        updated = self._repository.update_risk(case_id, risk=new_risk, updated_at=utc_now())
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case_id}")
        self._audit.record(
            AuditAction.CASE_RISK_CHANGED,
            actor=actor,
            case_id=case_id,
            result=new_risk.value,
            description=(
                f"Prioridad modificada de {case.risk_level.label.lower()} a "
                f"{new_risk.label.lower()}"
            ),
            detail={"from": case.risk_level.value, "to": new_risk.value, "reason": reason},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def assign(
        self,
        case_id: str,
        email: str | None,
        actor: User,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Case:
        """Asigna el responsable obligatorio; en un caso pendiente inicia la revision."""
        case = self.get(case_id)
        if case.status.is_closed:
            raise ConflictError("no se puede asignar un caso cerrado")
        if actor.role not in (Role.ADMIN, Role.SUPERVISOR, Role.SUPPORT):
            raise PermissionDeniedError("el rol no puede asignar responsables")
        clean_email = (email or "").strip().lower()
        if not clean_email:
            raise ValidationError("el caso debe tener un responsable asignado")
        target = self._users.get_by_email(clean_email)
        if target is None or not target.is_active:
            raise NotFoundError("el usuario asignado no existe o esta inactivo")
        if not can_be_responsible(actor.role, target.role):
            if actor.role is Role.SUPPORT:
                raise ValidationError("soporte TI solo puede asignar casos a analistas")
            raise ValidationError(
                f"el rol {target.role.label.lower()} no puede ser responsable de un caso"
            )
        now = utc_now()
        updated = self._repository.assign(
            case_id,
            email=target.email,
            full_name=target.full_name,
            updated_at=now,
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case_id}")
        started_review = case.status is CaseStatus.PENDING
        if started_review:
            updated = (
                self._repository.update_workflow(
                    case_id,
                    status=CaseStatus.IN_REVIEW,
                    updated_at=now,
                    resolution=None,
                    closed_at=None,
                    closed_by=None,
                    closed_by_role=None,
                )
                or updated
            )
        description = (
            f"Caso asignado a {target.full_name} ({target.role.label.lower()}); revision iniciada"
            if started_review
            else f"Caso reasignado a {target.full_name} ({target.role.label.lower()})"
        )
        self._audit.record(
            AuditAction.CASE_ASSIGNED,
            actor=actor,
            case_id=case_id,
            result="ok",
            description=description,
            detail={
                "from": case.assigned_to,
                "to": target.email,
                "assignee_role": target.role.value,
                "review_started": started_review,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def add_note(
        self,
        case_id: str,
        note: str,
        actor: User,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CaseNote:
        """Agrega una observacion sin alterar el registro del modelo."""
        case = self.get(case_id)
        if case.is_open and not case.assigned_to:
            raise ConflictError("asigna un responsable antes de dejar observaciones")
        clean = " ".join(note.split())
        if len(clean) < 3:
            raise ValidationError("la observacion esta vacia o es demasiado corta")
        if len(clean) > MAX_NOTE_LENGTH:
            raise ValidationError(f"la observacion supera {MAX_NOTE_LENGTH} caracteres")
        created = self._repository.add_note(
            case_id=case_id,
            author=actor.email,
            author_name=actor.full_name,
            note=clean,
            created_at=utc_now(),
        )
        self._audit.record(
            AuditAction.CASE_NOTE_ADDED,
            actor=actor,
            case_id=case_id,
            result="ok",
            description="Observacion agregada al caso",
            detail={"note": clean},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return created

    def edit_note(
        self,
        case_id: str,
        note_id: int,
        note: str,
        actor: User,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CaseNote:
        """Edita una observacion propia; administracion puede corregir cualquiera."""
        self.get(case_id)
        current = self._repository.get_note(note_id)
        if current is None or current.case_id != case_id:
            raise NotFoundError(f"observacion no encontrada: {note_id}")
        if current.author != actor.email and actor.role is not Role.ADMIN:
            raise PermissionDeniedError(
                "solo el autor o administracion puede editar la observacion"
            )
        clean = " ".join(note.split())
        if len(clean) < 3:
            raise ValidationError("la observacion esta vacia o es demasiado corta")
        if len(clean) > MAX_NOTE_LENGTH:
            raise ValidationError(f"la observacion supera {MAX_NOTE_LENGTH} caracteres")
        if clean == current.note:
            raise ConflictError("la observacion no cambio")
        updated = self._repository.update_note(
            note_id,
            note=clean,
            edited_by=actor.email,
            edited_at=utc_now(),
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"observacion no encontrada: {note_id}")
        self._audit.record(
            AuditAction.CASE_NOTE_EDITED,
            actor=actor,
            case_id=case_id,
            result="ok",
            description="Observacion editada",
            detail={"note_id": note_id, "before": current.note, "after": clean},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def export(self, query: CaseQuery) -> list[Case]:
        return self._repository.iter_all(query)

    # ------------------------------------------------------------- en lote
    def bulk_assign(
        self,
        case_ids: list[str],
        email: str,
        actor: User,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Asigna un responsable a varios casos y devuelve el resultado por caso."""
        return self._bulk(
            case_ids,
            lambda case_id: self.assign(
                case_id,
                email,
                actor,
                ip_address=ip_address,
                user_agent=user_agent,
            ),
        )

    def bulk_change_risk(
        self,
        case_ids: list[str],
        risk: str,
        actor: User,
        *,
        reason: str = "",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Ajusta la prioridad de varios casos."""
        return self._bulk(
            case_ids,
            lambda case_id: self.change_risk(
                case_id,
                risk,
                actor,
                reason=reason,
                ip_address=ip_address,
                user_agent=user_agent,
            ),
        )

    def _bulk(self, case_ids: list[str], operation: Callable[[str], Case]) -> dict[str, Any]:
        unique = list(dict.fromkeys(case_ids))
        if not unique:
            raise ValidationError("selecciona al menos un caso")
        if len(unique) > MAX_BULK_CASES:
            raise ValidationError(f"maximo {MAX_BULK_CASES} casos por operacion")
        results: list[dict[str, Any]] = []
        for case_id in unique:
            try:
                case = operation(case_id)
            except PlatformError as exc:
                results.append(
                    {
                        "case_id": case_id,
                        "ok": False,
                        "error": exc.message,
                        "code": exc.code,
                    }
                )
            else:
                results.append(
                    {
                        "case_id": case_id,
                        "ok": True,
                        "status": case.status.value,
                        "risk_level": case.risk_level.value,
                        "assigned_to": case.assigned_to,
                    }
                )
        succeeded = sum(1 for item in results if item["ok"])
        return {
            "results": results,
            "total": len(results),
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
        }

    # ------------------------------------------------------------ internos
    def _reopen(
        self,
        case: Case,
        actor: User,
        reason: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> Case:
        if actor.role is not Role.ADMIN or not has_permission(actor.role, CASES_REOPEN):
            raise PermissionDeniedError("solo administracion puede reabrir un caso")
        if len(reason) < MIN_REASON_LENGTH:
            raise ValidationError(
                "para reabrir un caso debes registrar un motivo de al menos "
                f"{MIN_REASON_LENGTH} caracteres"
            )
        now = utc_now()
        updated = self._repository.update_workflow(
            case.id,
            status=CaseStatus.IN_REVIEW,
            updated_at=now,
            resolution=None,
            closed_at=None,
            closed_by=None,
            closed_by_role=None,
            decision=None,
            decision_by=None,
            decision_by_name=None,
            decision_at=None,
            audit_validation=None,
            audit_validated_by=None,
            audit_validated_by_name=None,
            audit_validated_at=None,
            audit_validation_note=None,
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case.id}")
        self._audit.record(
            AuditAction.CASE_REOPENED,
            actor=actor,
            case_id=case.id,
            result="reopened",
            description="Caso reabierto: vuelve a revision humana",
            detail={
                "from": case.status.value,
                "to": CaseStatus.IN_REVIEW.value,
                "reason": reason,
                "previous_decision": case.decision.value if case.decision else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def _escalate(
        self,
        case: Case,
        actor: User,
        reason: str,
        decision: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> Case:
        self._authorize_escalation(actor, case)
        if len(reason) < MIN_REASON_LENGTH:
            raise ValidationError(
                "para escalar un caso debes registrar el motivo, las dudas y la "
                "justificacion de la revision"
            )
        preliminary = self._parse_decision(decision, required=False)
        now = utc_now()
        note = self._repository.add_note(
            case_id=case.id,
            author=actor.email,
            author_name=actor.full_name,
            note=reason,
            created_at=now,
        )
        updated = self._repository.update_workflow(
            case.id,
            status=CaseStatus.ESCALATED,
            updated_at=now,
            resolution=None,
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case.id}")
        self._audit.record(
            AuditAction.CASE_ESCALATED,
            actor=actor,
            case_id=case.id,
            result="escalated",
            description="Caso escalado a supervisor por duda del analista",
            detail={
                "from": case.status.value,
                "to": CaseStatus.ESCALATED.value,
                "reason": reason,
                "note_id": note.id,
                "preliminary_decision": preliminary.value if preliminary else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def _close(
        self,
        case: Case,
        actor: User,
        reason: str,
        decision: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> Case:
        self._authorize_closure(actor, case)
        if len(reason) < MIN_REASON_LENGTH:
            raise ValidationError(
                "para cerrar el caso debes registrar tus observaciones "
                f"(minimo {MIN_REASON_LENGTH} caracteres)"
            )
        resolved = self._parse_decision(decision, required=True)
        now = utc_now()
        updated = self._repository.update_workflow(
            case.id,
            status=CaseStatus.CLOSED,
            updated_at=now,
            resolution=reason,
            closed_at=now,
            closed_by=actor.email,
            closed_by_role=actor.role.value,
            decision=resolved,
            decision_by=actor.email,
            decision_by_name=actor.full_name,
            decision_at=now,
            audit_validation=AuditValidation.PENDING,
            audit_validated_by=None,
            audit_validated_by_name=None,
            audit_validated_at=None,
            audit_validation_note=None,
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case.id}")
        note = self._repository.add_note(
            case_id=case.id,
            author=actor.email,
            author_name=actor.full_name,
            note=f"Clasificacion {resolved.label}: {reason}",
            created_at=now,
        )
        self._audit.record(
            AuditAction.CASE_CLOSED,
            actor=actor,
            case_id=case.id,
            result=resolved.value,
            description=(
                f"Caso cerrado por {actor.role.label.lower()} con clasificacion {resolved.label}"
            ),
            detail={
                "from": case.status.value,
                "to": CaseStatus.CLOSED.value,
                "decision": resolved.value,
                "reason": reason,
                "note_id": note.id,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return updated

    def _authorize_escalation(self, actor: User, case: Case) -> None:
        if case.status not in (CaseStatus.IN_REVIEW, CaseStatus.RETURNED):
            raise ConflictError("el caso no esta en un nivel que permita escalar")
        if not case.assigned_to:
            raise ConflictError("asigna un responsable antes de operar el caso")
        if actor.role is Role.ADMIN:
            return
        if actor.role is not Role.ANALYST:
            raise PermissionDeniedError("solo el analista escala el caso a supervisor")
        if case.assigned_to != actor.email:
            raise PermissionDeniedError("solo el analista asignado puede escalar el caso")

    def _authorize_closure(self, actor: User, case: Case) -> None:
        if case.status not in (
            CaseStatus.IN_REVIEW,
            CaseStatus.ESCALATED,
            CaseStatus.RETURNED,
        ):
            raise ConflictError("el caso no admite cierre en su estado actual")
        if not case.assigned_to:
            raise ConflictError("asigna un responsable antes de operar el caso")
        if actor.role is Role.ADMIN:
            return
        if actor.role is Role.SUPERVISOR:
            if case.status is not CaseStatus.ESCALATED:
                raise ConflictError("el supervisor solo cierra casos escalados")
            return
        if actor.role is Role.ANALYST:
            if case.status not in (CaseStatus.IN_REVIEW, CaseStatus.RETURNED):
                raise ConflictError("el analista solo cierra casos de su nivel")
            if case.assigned_to != actor.email:
                raise PermissionDeniedError("solo el analista asignado puede cerrar el caso")
            return
        raise PermissionDeniedError("el rol no puede cerrar casos")

    @staticmethod
    def _parse_decision(value: str | None, *, required: bool) -> CaseResult | None:
        if value in (None, ""):
            if required:
                raise ValidationError("debes seleccionar la clasificacion: Real o Fake")
            return None
        try:
            return CaseResult(str(value))
        except ValueError as exc:
            raise ValidationError("clasificacion invalida: usa real o fake") from exc
