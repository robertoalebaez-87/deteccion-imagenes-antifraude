"""Pruebas del semáforo de SLA (patrón AAA)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from deteccion_imagenes_antifraude.domain.sla import evaluate_sla, targets_from

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
TARGETS = targets_from(assignment_minutes=60, review_hours=24, close_hours=72)


def test_caso_dentro_del_sla() -> None:
    # Arrange: asignado a los 35 min y revisado hace 25 min.
    created = NOW - timedelta(hours=1)
    assigned = NOW - timedelta(minutes=25)

    # Act
    result = evaluate_sla(
        created_at=created,
        assigned_at=assigned,
        closed_at=None,
        now=NOW,
        targets=TARGETS,
    )

    # Assert
    assert result["state"] == "ok"
    assert result["emoji"] == "🟢"
    assert result["assignment_seconds"] == 2100
    assert result["review_seconds"] == 1500
    assert result["close_seconds"] == 3600
    assert result["is_closed"] is False


def test_caso_proximo_a_vencer() -> None:
    # 79 % del objetivo de revisión (24 h).
    result = evaluate_sla(
        created_at=NOW - timedelta(hours=19),
        assigned_at=NOW - timedelta(hours=19),
        closed_at=None,
        now=NOW,
        targets=TARGETS,
    )

    assert result["state"] == "warning"
    assert result["emoji"] == "🟡"


def test_caso_vencido() -> None:
    result = evaluate_sla(
        created_at=NOW - timedelta(hours=80),
        assigned_at=NOW - timedelta(hours=30),
        closed_at=None,
        now=NOW,
        targets=TARGETS,
    )

    assert result["state"] == "overdue"
    assert result["emoji"] == "🔴"


def test_caso_cerrado_se_mide_contra_el_cierre() -> None:
    # Arrange: cerrado a las 80 h de creado (objetivo 72 h).
    created = NOW - timedelta(hours=100)
    assigned = NOW - timedelta(hours=90)
    closed = NOW - timedelta(hours=20)

    # Act
    result = evaluate_sla(
        created_at=created,
        assigned_at=assigned,
        closed_at=closed,
        now=NOW,
        targets=TARGETS,
    )

    # Assert
    assert result["is_closed"] is True
    assert result["state"] == "overdue"
    assert result["review_seconds"] == 70 * 3600
    assert result["close_seconds"] == 80 * 3600


def test_sin_asignacion_solo_evalua_el_cierre() -> None:
    result = evaluate_sla(
        created_at=NOW - timedelta(minutes=10),
        assigned_at=None,
        closed_at=None,
        now=NOW,
        targets=TARGETS,
    )

    assert result["assignment_seconds"] is None
    assert result["review_seconds"] is None
    assert result["state"] == "ok"
