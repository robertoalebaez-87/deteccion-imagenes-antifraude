"""Cálculos puros del monitoreo de deriva del score."""

from __future__ import annotations

import pytest

from deteccion_imagenes_antifraude.services.analytics_service import (
    _drift_level,
    _ks,
    _psi,
    _score_bins,
)


def test_histograma_agrupa_por_deciles() -> None:
    # Arrange
    scores = [0.0, 0.05, 0.15, 0.99, 1.0]

    # Act
    bins = _score_bins(scores)

    # Assert
    assert bins[0] == 2
    assert bins[1] == 1
    assert bins[9] == 2
    assert sum(bins) == len(scores)


def test_psi_es_cero_si_la_distribucion_no_cambia() -> None:
    # Arrange
    expected = [10, 20, 30, 40]

    # Act
    value = _psi(expected, expected)

    # Assert
    assert value == pytest.approx(0.0, abs=1e-3)


def test_psi_crece_cuando_la_distribucion_se_mueve() -> None:
    # Arrange: toda la masa pasa del segundo tramo al primero.
    expected = [50, 50]
    actual = [90, 10]

    # Act
    value = _psi(expected, actual)

    # Assert
    assert value > 0.25


def test_ks_mide_la_distancia_maxima_acumulada() -> None:
    # Arrange / Act
    equal = _ks([0.1, 0.4, 0.9], [0.1, 0.4, 0.9])
    disjoint = _ks([0.1, 0.2], [0.8, 0.9])

    # Assert
    assert equal == 0.0
    assert disjoint == 1.0


def test_ks_sin_muestras_no_inventa() -> None:
    assert _ks([], [0.5]) == 0.0


@pytest.mark.parametrize(
    ("psi", "ks", "level"),
    [
        (0.05, 0.03, "ok"),
        (0.12, 0.03, "warning"),
        (0.03, 0.15, "warning"),
        (0.3, 0.03, "high"),
        (0.03, 0.25, "high"),
    ],
)
def test_nivel_de_deriva_por_psi_y_ks(psi: float, ks: float, level: str) -> None:
    # Arrange / Act
    resolved, label, interpretation = _drift_level(psi, ks)

    # Assert
    assert resolved == level
    assert label
    assert interpretation
