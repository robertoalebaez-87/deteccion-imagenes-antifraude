"""Resumen ejecutivo determinista de la analítica."""

from __future__ import annotations

from deteccion_imagenes_antifraude.services.analytics_service import _executive_summary


def test_resumen_ejecutivo_vacio_no_inventa_conclusiones() -> None:
    # Arrange / Act
    summary = _executive_summary({"total": 0}, {}, {})

    # Assert
    assert summary["empty"] is True
    assert "No hay casos" in summary["headline"]
    assert summary["source"] == "rules"
    assert summary["bullets"]


def test_resumen_ejecutivo_reformula_las_cifras_calculadas() -> None:
    # Arrange
    kpis = {
        "total": 10,
        "fake": 4,
        "fake_rate": 0.4,
        "critical": 8,
        "critical_rate": 0.8,
        "avg_score": 0.55,
        "avg_latency_ms": 120.0,
        "open": 6,
        "pending_validation": 3,
        "labeled": 5,
        "label_coverage": 0.5,
        "low_confidence": 2,
    }
    risk = {
        "critical": {"label": "Crítico", "total": 8},
        "low": {"label": "Bajo", "total": 2},
    }
    status = {
        "in_review": {"label": "En revisión", "total": 6},
        "closed": {"label": "Cerrado", "total": 4},
    }

    # Act
    summary = _executive_summary(kpis, risk, status)

    # Assert
    assert "10 casos" in summary["headline"]
    assert "4 Fake" in summary["headline"]
    assert any("Crítico" in bullet for bullet in summary["bullets"])
    assert any("En revisión" in bullet for bullet in summary["bullets"])
    assert any("baja confianza" in bullet for bullet in summary["bullets"])
    assert len(summary["bullets"]) <= 5
