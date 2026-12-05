"""Pruebas unitarias del scoring auditable (patron AAA)."""

from __future__ import annotations

import pytest

from deteccion_imagenes_antifraude.scoring import (
    aggregate_fake_probability,
    clamp_unit,
    score_from_logits,
    score_from_probabilities,
    softmax,
)

BINARY_LABELS = {0: "real", 1: "fake"}


def test_softmax_devuelve_probabilidades_que_suman_uno() -> None:
    # Arrange
    logits = [2.0, 1.0, 0.1]

    # Act
    probabilities = softmax(logits)

    # Assert
    assert sum(probabilities) == pytest.approx(1.0)
    assert all(0.0 <= value <= 1.0 for value in probabilities)


def test_softmax_rechaza_lista_vacia() -> None:
    # Arrange / Act / Assert
    with pytest.raises(ValueError):
        softmax([])


def test_clamp_unit_recorta_al_rango_valido() -> None:
    # Arrange / Act / Assert
    assert clamp_unit(-0.5) == 0.0
    assert clamp_unit(1.5) == 1.0
    assert clamp_unit(0.42) == pytest.approx(0.42)


def test_aggregate_detecta_la_etiqueta_fake() -> None:
    # Arrange
    probabilities = [0.1, 0.9]

    # Act
    score = aggregate_fake_probability(probabilities, BINARY_LABELS)

    # Assert
    assert score == pytest.approx(0.9)


def test_aggregate_suma_etiquetas_deepfake_sinteticas() -> None:
    # Arrange
    probabilities = [0.2, 0.3, 0.5]
    id2label = {0: "real", 1: "deepfake", 2: "ai_generated"}

    # Act
    score = aggregate_fake_probability(probabilities, id2label)

    # Assert
    assert score == pytest.approx(0.8)


def test_aggregate_asume_binario_si_no_reconoce_etiquetas() -> None:
    # Arrange
    probabilities = [0.25, 0.75]
    id2label = {0: "clase_a", 1: "clase_b"}

    # Act
    score = aggregate_fake_probability(probabilities, id2label)

    # Assert
    assert score == pytest.approx(0.75)


def test_score_sobre_umbral_es_fake_con_revision_prioritaria() -> None:
    # Arrange
    probabilities = [0.3, 0.7]

    # Act
    result = score_from_probabilities(
        probabilities, BINARY_LABELS, threshold=0.5, confidence_floor=0.6
    )

    # Assert
    assert result.label == "fake"
    assert result.recommendation == "review_priority"
    assert result.score == pytest.approx(0.7)
    assert result.low_confidence is False


def test_score_bajo_umbral_es_real_con_flujo_normal() -> None:
    # Arrange
    probabilities = [0.8, 0.2]

    # Act
    result = score_from_probabilities(
        probabilities, BINARY_LABELS, threshold=0.5, confidence_floor=0.6
    )

    # Assert
    assert result.label == "real"
    assert result.recommendation == "standard_flow"


def test_score_marca_baja_confianza_si_maximo_bajo_el_piso() -> None:
    # Arrange
    probabilities = [0.55, 0.45]

    # Act
    result = score_from_probabilities(
        probabilities, BINARY_LABELS, threshold=0.5, confidence_floor=0.6
    )

    # Assert
    assert result.low_confidence is True


def test_score_desde_logits_es_consistente_con_probabilidades() -> None:
    # Arrange
    logits = [0.0, 3.0]
    expected = softmax(logits)

    # Act
    result = score_from_logits(logits, BINARY_LABELS, threshold=0.5, confidence_floor=0.6)

    # Assert
    assert result.score == pytest.approx(expected[1])
    assert result.label == "fake"
