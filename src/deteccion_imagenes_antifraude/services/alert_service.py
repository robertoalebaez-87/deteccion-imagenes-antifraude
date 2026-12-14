"""Alertas operativas derivadas de reglas sobre los casos.

No es un motor de fraude ni decide nada: avisa de trabajo pendiente (SLA,
validaciones del auditor, duplicados, retencion, baja confianza) para que el
equipo humano actue. Cada alerta enlaza a los casos que la motivan y declara
su severidad; sin casos, no se inventa nada.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..domain.clock import to_iso, utc_now
from ..domain.enums import CaseStatus
from ..domain.models import Case
from ..domain.sla import OVERDUE, WARNING, evaluate_sla, targets_from
from ..repositories.case_repository import CaseQuery, CaseRepository
from ..settings import Settings

SEVERITY_ORDER = ("critical", "warning", "info")
_MAX_CASE_IDS = 6
_RETENTION_WARNING_DAYS = 7
_AUDIT_WAIT_HOURS = 24
_CRITICAL_AGE_HOURS = 24


@dataclass(frozen=True, slots=True)
class Alert:
    """Aviso operativo con los casos que lo motivan."""

    key: str
    severity: str
    title: str
    detail: str
    count: int
    case_ids: tuple[str, ...] = ()
    action: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "severity": self.severity,
            "title": self.title,
            "detail": self.detail,
            "count": self.count,
            "case_ids": list(self.case_ids),
            "action": self.action,
        }


class AlertService:
    """Calcula las alertas vigentes a partir del estado de los casos."""

    def __init__(self, cases: CaseRepository, settings: Settings) -> None:
        self._cases = cases
        self._settings = settings

    def summary(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Alertas ordenadas por severidad y conteo."""
        moment = now or utc_now()
        cases = self._cases.iter_all(CaseQuery(sort="queue"))
        alerts = [
            *self._sla_alerts(cases, moment),
            *self._validation_alerts(cases, moment),
            *self._critical_alerts(cases, moment),
            *self._duplicate_alerts(cases),
            *self._retention_alerts(cases, moment),
            *self._low_confidence_alerts(cases),
        ]
        alerts.sort(key=lambda item: (SEVERITY_ORDER.index(item.severity), -item.count, item.title))
        return {
            "generated_at": to_iso(moment),
            "total": sum(item.count for item in alerts),
            "by_severity": {
                severity: sum(item.count for item in alerts if item.severity == severity)
                for severity in SEVERITY_ORDER
            },
            "alerts": [item.as_dict() for item in alerts],
        }

    # ---------------------------------------------------------------- reglas
    def _sla_alerts(self, cases: list[Case], now: datetime) -> list[Alert]:
        targets = targets_from(
            assignment_minutes=self._settings.sla_assignment_minutes,
            review_hours=self._settings.sla_review_hours,
            close_hours=self._settings.sla_close_hours,
        )
        overdue: list[str] = []
        due_soon: list[str] = []
        for case in cases:
            if case.status.is_closed:
                continue
            sla = evaluate_sla(
                created_at=case.created_at,
                assigned_at=case.assigned_at,
                closed_at=case.closed_at,
                now=now,
                targets=targets,
            )
            if sla["state"] == OVERDUE:
                overdue.append(case.id)
            elif sla["state"] == WARNING:
                due_soon.append(case.id)
        alerts: list[Alert] = []
        if overdue:
            alerts.append(
                Alert(
                    key="sla_overdue",
                    severity="critical",
                    title="SLA vencido",
                    detail=(
                        f"{len(overdue)} casos abiertos superaron su objetivo de "
                        "asignación, revisión o cierre."
                    ),
                    count=len(overdue),
                    case_ids=_case_ids(overdue),
                    action="#/dashboard",
                )
            )
        if due_soon:
            alerts.append(
                Alert(
                    key="sla_due_soon",
                    severity="warning",
                    title="SLA próximo a vencer",
                    detail=f"{len(due_soon)} casos abiertos están al 75 % o más de su objetivo.",
                    count=len(due_soon),
                    case_ids=_case_ids(due_soon),
                    action="#/dashboard",
                )
            )
        return alerts

    def _validation_alerts(self, cases: list[Case], now: datetime) -> list[Alert]:
        waiting = [
            case.id
            for case in cases
            if case.status is CaseStatus.CLOSED
            and case.closed_at is not None
            and now - case.closed_at >= timedelta(hours=_AUDIT_WAIT_HOURS)
        ]
        if not waiting:
            return []
        return [
            Alert(
                key="audit_pending",
                severity="warning",
                title="Cierres esperando auditoría",
                detail=(
                    f"{len(waiting)} cierres llevan más de {_AUDIT_WAIT_HOURS} h "
                    "pendientes de validación final."
                ),
                count=len(waiting),
                case_ids=_case_ids(waiting),
                action="#/explorer?status=closed",
            )
        ]

    def _critical_alerts(self, cases: list[Case], now: datetime) -> list[Alert]:
        aged = [
            case.id
            for case in cases
            if case.is_open
            and case.risk_level.value == "critical"
            and now - case.created_at >= timedelta(hours=_CRITICAL_AGE_HOURS)
        ]
        if not aged:
            return []
        return [
            Alert(
                key="critical_aged",
                severity="warning",
                title="Casos críticos con más de 24 h abiertos",
                detail="La prioridad crítica pierde sentido si la revisión no avanza.",
                count=len(aged),
                case_ids=_case_ids(aged),
                action="#/explorer?risk=critical",
            )
        ]

    def _duplicate_alerts(self, cases: list[Case]) -> list[Alert]:
        by_hash: dict[str, list[str]] = {}
        for case in cases:
            if case.image_hash:
                by_hash.setdefault(case.image_hash, []).append(case.id)
        duplicated = {image_hash: ids for image_hash, ids in by_hash.items() if len(ids) > 1}
        if not duplicated:
            return []
        involved = [case_id for ids in duplicated.values() for case_id in ids]
        return [
            Alert(
                key="duplicate_evidence",
                severity="info",
                title="Evidencia duplicada",
                detail=(
                    f"{len(duplicated)} huellas SHA-256 aparecen en más de un caso "
                    f"({len(involved)} casos en total)."
                ),
                count=len(duplicated),
                case_ids=_case_ids(involved),
                action="#/explorer",
            )
        ]

    def _retention_alerts(self, cases: list[Case], now: datetime) -> list[Alert]:
        expiring = [
            case.id
            for case in cases
            if case.original_path
            and case.created_at + timedelta(days=case.retention_days)
            <= now + timedelta(days=_RETENTION_WARNING_DAYS)
        ]
        if not expiring:
            return []
        return [
            Alert(
                key="retention_expiring",
                severity="info",
                title="Evidencias próximas a purgarse",
                detail=(
                    f"{len(expiring)} casos alcanzan su retención en "
                    f"{_RETENTION_WARNING_DAYS} días o menos."
                ),
                count=len(expiring),
                case_ids=_case_ids(expiring),
                action="#/explorer",
            )
        ]

    def _low_confidence_alerts(self, cases: list[Case]) -> list[Alert]:
        doubtful = [case.id for case in cases if case.is_open and case.low_confidence]
        if not doubtful:
            return []
        return [
            Alert(
                key="low_confidence",
                severity="info",
                title="Baja confianza acumulada",
                detail=f"{len(doubtful)} casos abiertos requieren lectura cuidadosa del analista.",
                count=len(doubtful),
                case_ids=_case_ids(doubtful),
                action="#/risk",
            )
        ]


def _case_ids(values: list[str]) -> tuple[str, ...]:
    """Cap acotado de identificadores para no inflar la respuesta."""
    return tuple(sorted(values)[:_MAX_CASE_IDS])


__all__ = ["SEVERITY_ORDER", "Alert", "AlertService"]
