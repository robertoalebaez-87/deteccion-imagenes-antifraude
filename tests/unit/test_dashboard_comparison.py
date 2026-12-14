"""Comparación del tablero contra el periodo anterior."""

from __future__ import annotations

from typing import Any

import pytest

from deteccion_imagenes_antifraude.services.dashboard_service import DashboardService, _delta
from deteccion_imagenes_antifraude.settings import Settings


class _Repository:
    """Doble con agregados fijos para el periodo anterior."""

    def __init__(self, totals: dict[str, Any]) -> None:
        self.totals = totals
        self.queries: list[Any] = []

    def aggregates(self, query: Any) -> dict[str, Any]:
        self.queries.append(query)
        return {"totals": self.totals}


def _service(totals: dict[str, Any]) -> tuple[DashboardService, _Repository]:
    repository = _Repository(totals)
    return DashboardService(repository, Settings(jwt_secret="x" * 40)), repository


def test_delta_calcula_diferencia_y_tasa() -> None:
    # Arrange / Act
    positive = _delta(10, 8)
    from_zero = _delta(3, 0)
    missing = _delta(None, 4)

    # Assert
    assert positive == {"current": 10, "previous": 8, "delta": 2.0, "rate": 0.25}
    assert from_zero["rate"] is None
    assert missing["delta"] is None


def test_comparacion_usa_la_ventana_anterior_de_igual_duracion() -> None:
    # Arrange
    service, repository = _service({"total": 4, "fake": 1, "mean_score": 0.4})
    current = {
        "total": 6,
        "fake": 3,
        "critical": 0,
        "open_cases": 2,
        "pending_validation": 1,
        "definitive": 1,
        "avg_score": 0.5,
    }

    # Act
    comparison = service._comparison("2026-12-01", "2026-12-10", current)

    # Assert: 10 días → periodo previo 2026-11-21 .. 2026-11-30.
    assert comparison["available"] is True
    assert comparison["previous_period"] == {
        "date_from": "2026-11-21",
        "date_to": "2026-11-30",
        "days": 10,
    }
    assert comparison["deltas"]["total"]["delta"] == 2.0
    assert comparison["deltas"]["fake"]["rate"] == 2.0
    assert repository.queries[0].date_from == "2026-11-21"


def test_sin_ventana_temporal_no_hay_comparacion() -> None:
    # Arrange
    service, repository = _service({})

    # Act
    comparison = service._comparison(None, None, {"total": 1})

    # Assert
    assert comparison == {"available": False, "reason": "sin ventana temporal comparable"}
    assert repository.queries == []


@pytest.mark.parametrize("start,end", [("2026-13-01", "2026-12-10"), ("2026-12-10", "2026-12-01")])
def test_fechas_invalidas_no_comparan(start: str, end: str) -> None:
    # Arrange
    service, _ = _service({})

    # Act / Assert
    assert service._comparison(start, end, {})["available"] is False
