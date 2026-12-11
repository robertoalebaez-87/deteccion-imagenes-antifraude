"""Reglas de negocio de los casos antifraude."""

from __future__ import annotations

from ..domain.clock import utc_now
from ..domain.enums import AuditAction, CaseStatus, RiskLevel, Role
from ..domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from ..domain.models import AuditEvent, Case, CaseNote, User
from ..domain.permissions import ALLOWED_TRANSITIONS, CASES_REOPEN, has_permission
from ..repositories.case_repository import CaseQuery, CaseRepository
from ..repositories.user_repository import UserRepository
from .audit_service import AuditService

MIN_REASON_LENGTH = 8
MAX_NOTE_LENGTH = 2000


class CaseService:
    """Ciclo de vida, asignacion y observaciones de casos."""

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
                "audit_line": case.audit_line,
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

    # ------------------------------------------------------------ acciones
    def transition(
        self,
        case_id: str,
        target: str,
        actor: User,
        *,
        reason: str = "",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Case:
        """Cambia el estado aplicando permisos por rol y transiciones validas."""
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
        self._authorize_transition(actor, case, new_status)
        clean_reason = " ".join(reason.split())
        if new_status.is_closed and len(clean_reason) < MIN_REASON_LENGTH:
            raise ValidationError(
                "para cerrar un caso debes registrar un motivo de al menos "
                f"{MIN_REASON_LENGTH} caracteres"
            )
        if new_status is CaseStatus.ESCALATED and len(clean_reason) < MIN_REASON_LENGTH:
            raise ValidationError("para escalar un caso debes registrar un motivo")
        if new_status is CaseStatus.AUDIT and len(clean_reason) < MIN_REASON_LENGTH:
            raise ValidationError("para enviar a auditoria debes registrar el motivo de la duda")
        if case.status.is_closed and len(clean_reason) < MIN_REASON_LENGTH:
            raise ValidationError(
                "para reabrir un caso debes registrar un motivo de al menos "
                f"{MIN_REASON_LENGTH} caracteres"
            )

        now = utc_now()
        closed_at = now if new_status.is_closed else None
        closed_by = actor.email if new_status.is_closed else None
        if new_status.is_closed:
            resolution = clean_reason
        elif case.status.is_closed:
            # Al reabrir, la resolucion anterior deja de aplicar: el motivo de
            # la reapertura queda en el historial auditable.
            resolution = None
        else:
            resolution = clean_reason or case.resolution
        updated = self._repository.update_status(
            case_id,
            status=new_status,
            updated_at=now,
            resolution=resolution,
            closed_at=closed_at,
            closed_by=closed_by,
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"caso no encontrado: {case_id}")
        note = None
        if new_status in (CaseStatus.ESCALATED, CaseStatus.AUDIT):
            # Cada escalacion exige una nota visible en el caso, no solo el
            # motivo del evento auditable.
            note = self._repository.add_note(
                case_id=case_id,
                author=actor.email,
                author_name=actor.full_name,
                note=clean_reason,
                created_at=now,
            )
        action = _transition_action(case.status, new_status)
        self._audit.record(
            action,
            actor=actor,
            case_id=case_id,
            result=new_status.value,
            description=_transition_description(case.status, new_status),
            detail={
                "from": case.status.value,
                "to": new_status.value,
                "reason": clean_reason,
                "note_id": note.id if note else None,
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
        clean_email = (email or "").strip().lower()
        if not clean_email:
            raise ValidationError("el caso debe tener un responsable asignado")
        target = self._users.get_by_email(clean_email)
        if target is None or not target.is_active:
            raise NotFoundError("el usuario asignado no existe o esta inactivo")
        if target.role is Role.AUDITOR:
            raise ValidationError("un auditor no puede ser responsable de un caso")
        if actor.role not in (Role.ADMIN, Role.SUPERVISOR):
            if actor.role is not Role.ANALYST:
                raise PermissionDeniedError("el rol no puede asignar responsables")
            if case.status is not CaseStatus.PENDING or case.assigned_to:
                raise PermissionDeniedError(
                    "el analista solo asigna el responsable inicial; "
                    "las reasignaciones corresponden a supervision"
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
                self._repository.update_status(
                    case_id,
                    status=CaseStatus.IN_REVIEW,
                    updated_at=now,
                    resolution=case.resolution,
                    closed_at=None,
                    closed_by=None,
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

    def export(self, query: CaseQuery) -> list[Case]:
        return self._repository.iter_all(query)

    # ------------------------------------------------------------ internos
    def _authorize_transition(self, actor: User, case: Case, target: CaseStatus) -> None:
        if case.status.is_closed:
            if actor.role is not Role.ADMIN or not has_permission(actor.role, CASES_REOPEN):
                raise PermissionDeniedError("solo administracion puede reabrir un caso cerrado")
            return
        if not case.assigned_to:
            raise ConflictError("asigna un responsable antes de operar el caso")
        if target is CaseStatus.ESCALATED:
            if actor.role not in (Role.ANALYST, Role.ADMIN):
                raise PermissionDeniedError("solo el analista escala el caso a supervision")
            return
        if target is CaseStatus.AUDIT:
            if actor.role not in (Role.SUPERVISOR, Role.ADMIN):
                raise PermissionDeniedError("solo el supervisor escala el caso a auditoria")
            return
        if target.is_closed:
            if actor.role not in (Role.AUDITOR, Role.ADMIN):
                raise PermissionDeniedError("solo auditoria cierra el caso")
            if case.status is not CaseStatus.AUDIT:
                raise ConflictError("el caso debe estar en auditoria antes de cerrarse")
            return
        raise PermissionDeniedError("el rol no puede modificar casos")


def _transition_action(previous: CaseStatus, status: CaseStatus) -> AuditAction:
    if previous.is_closed and status is CaseStatus.IN_REVIEW:
        return AuditAction.CASE_REOPENED
    return {
        CaseStatus.IN_REVIEW: AuditAction.CASE_REVIEW_STARTED,
        CaseStatus.AUDIT: AuditAction.CASE_AUDIT_REQUESTED,
        CaseStatus.ESCALATED: AuditAction.CASE_ESCALATED,
        CaseStatus.CONFIRMED_FRAUD: AuditAction.CASE_CONFIRMED,
        CaseStatus.DISCARDED: AuditAction.CASE_DISCARDED,
    }.get(status, AuditAction.CASE_STATUS_CHANGED)


def _transition_description(previous: CaseStatus, status: CaseStatus) -> str:
    if previous.is_closed and status is CaseStatus.IN_REVIEW:
        return "Caso reabierto: vuelve a revision humana"
    return {
        CaseStatus.IN_REVIEW: "Caso revisado: revision humana iniciada",
        CaseStatus.AUDIT: "Caso escalado a auditoria por duda de supervision",
        CaseStatus.ESCALATED: "Caso escalado a supervision por duda del analista",
        CaseStatus.CONFIRMED_FRAUD: "Caso cerrado por auditoria: fraude confirmado",
        CaseStatus.DISCARDED: "Caso cerrado por auditoria: descartado",
    }.get(status, f"Estado cambiado a {status.label}")
