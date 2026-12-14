"""Desglose determinista de la prioridad de revisión."""

from __future__ import annotations

import pytest

from deteccion_imagenes_antifraude.cases import explain_priority, priority_for


@pytest.mark.parametrize(
    ("score", "threshold", "low_confidence", "expected"),
    [
        (0.90, 0.50, False, "critical"),
        (0.85, 0.50, False, "critical"),
        (0.60, 0.50, False, "high"),
        (0.50, 0.50, False, "high"),
        (0.40, 0.50, False, "medium"),
        (0.10, 0.50, True, "medium"),
        (0.10, 0.50, False, "low"),
    ],
)
def test_explain_priority_coincide_con_priority_for(
    score: float, threshold: float, low_confidence: bool, expected: str
) -> None:
    # Arrange / Act
    explanation = explain_priority(score, threshold, low_confidence)

    # Assert
    assert explanation["level"] == expected
    assert explanation["level"] == priority_for(score, threshold, low_confidence)
    assert explanation["reasons"]
    assert explanation["next_step"]
    assert explanation["is_fraud_verdict"] is False


def test_prioridad_critica_declara_ambos_cortes() -> None:
    # Arrange / Act
    explanation = explain_priority(0.92, 0.50)

    # Assert
    assert "crítico" in explanation["reasons"][0].lower()
    assert explanation["inputs"] == {"score": 0.92, "threshold": 0.5, "low_confidence": False}


def test_prioridad_media_por_cercania_explica_el_margen() -> None:
    # Arrange / Act
    explanation = explain_priority(0.42, 0.50)

    # Assert
    assert explanation["level"] == "medium"
    assert "por debajo" in explanation["reasons"][0]
    assert "8.0 pts" in explanation["reasons"][0]


def test_prioridad_baja_no_alarma() -> None:
    # Arrange / Act
    explanation = explain_priority(0.10, 0.50)

    # Assert
    assert explanation["level"] == "low"
    assert "no marcó baja confianza" in explanation["reasons"][0]
