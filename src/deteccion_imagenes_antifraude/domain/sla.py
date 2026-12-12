"""Evaluacion del SLA de revision de un caso.

El SLA es operativo, no una conclusion sobre la evidencia: mide cuanto tarda
el equipo humano en asignar, revisar y cerrar. El semaforo resume el peor
indicador del caso:

* 🟢 dentro del SLA,
* 🟡 proximo a vencer (>= 75 % del objetivo),
* 🔴 vencido.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

OK = "ok"
WARNING = "warning"
OVERDUE = "overdue"

_STATE_LABELS = {
    OK: "Dentro del SLA",
    WARNING: "Proximo a vencer",
    OVERDUE: "Vencido",
}
_STATE_EMOJI = {OK: "🟢", WARNING: "🟡", OVERDUE: "🔴"}
_WARNING_RATIO = 0.75


@dataclass(frozen=True, slots=True)
class SlaTargets:
    """Objetivos del SLA en segundos."""

    assignment_seconds: float
    review_seconds: float
    close_seconds: float


def targets_from(
    *,
    assignment_minutes: int,
    review_hours: int,
    close_hours: int,
) -> SlaTargets:
    """Construye los objetivos a partir de la configuracion de la plataforma."""
    return SlaTargets(
        assignment_seconds=assignment_minutes * 60.0,
        review_seconds=review_hours * 3600.0,
        close_seconds=close_hours * 3600.0,
    )


def evaluate_sla(
    *,
    created_at: datetime,
    assigned_at: datetime | None,
    closed_at: datetime | None,
    now: datetime,
    targets: SlaTargets,
) -> dict[str, object]:
    """Tiempos del caso y semaforo del SLA vigente."""
    end = closed_at or now
    assignment = _seconds(created_at, assigned_at)
    review = _seconds(assigned_at, end)
    close = _seconds(created_at, end)
    ratios = {
        "assignment": _ratio(assignment, targets.assignment_seconds),
        "review": _ratio(review, targets.review_seconds),
        "close": _ratio(close, targets.close_seconds),
    }
    worst = max((value for value in ratios.values() if value is not None), default=0.0)
    state = _state(worst)
    return {
        "state": state,
        "label": _STATE_LABELS[state],
        "emoji": _STATE_EMOJI[state],
        "ratio": round(worst, 4),
        "is_closed": closed_at is not None,
        "assignment_seconds": _round(assignment),
        "review_seconds": _round(review),
        "close_seconds": _round(close),
        "targets": {
            "assignment_seconds": targets.assignment_seconds,
            "review_seconds": targets.review_seconds,
            "close_seconds": targets.close_seconds,
        },
    }


def _seconds(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return max(0.0, (end - start).total_seconds())


def _ratio(value: float | None, target: float) -> float | None:
    if value is None or target <= 0:
        return None
    return value / target


def _state(ratio: float) -> str:
    if ratio >= 1.0:
        return OVERDUE
    if ratio >= _WARNING_RATIO:
        return WARNING
    return OK


def _round(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None
