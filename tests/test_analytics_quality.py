"""Pruebas unitarias de la calidad analitica del modelo y del revisor.

Cubre los calculos que no dependen de la base de datos:

- Intervalos bootstrap de las metricas binarias.
- ECE y Brier de la calibracion del score.
- Kappa de Cohen y agregados por revisor.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude.services.analytics_service import (
    MINIMUM_METRIC_SAMPLE,
    _bootstrap_intervals,
    _calibration_quality,
    _frozen_report,
    _kappa,
    _reviewer_summary,
    _reviewers_payload,
    threshold_summary,
)


def test_bootstrap_requiere_minimo_de_casos() -> None:
    # Arrange
    labels = [
        {"result": "fake", "decision": "fake"},
        {"result": "real", "decision": "real"},
    ]

    # Act
    uncertainty = _bootstrap_intervals(labels)

    # Assert
    assert uncertainty["insufficient"] is True
    assert uncertainty["metrics"] == {}


def test_bootstrap_devuelve_intervalos_ordenados() -> None:
    # Arrange
    labels = [
        {"result": "fake", "decision": "fake"},
        {"result": "fake", "decision": "fake"},
        {"result": "fake", "decision": "real"},
        {"result": "real", "decision": "real"},
        {"result": "real", "decision": "real"},
        {"result": "real", "decision": "fake"},
    ]

    # Act
    uncertainty = _bootstrap_intervals(labels, iterations=100)

    # Assert
    assert uncertainty["insufficient"] is False
    assert set(uncertainty["metrics"]) == {"accuracy", "recall", "precision", "fpr"}
    for low, high in uncertainty["metrics"].values():
        assert 0.0 <= low <= high <= 1.0


def test_calibracion_calcula_ece_y_brier() -> None:
    # Arrange
    calibration = [{"total": 2, "fake_rate": 0.5, "mean_score": 0.4}]
    labels = [
        {"decision": "fake", "score": 0.6},
        {"decision": "real", "score": 0.2},
    ]

    # Act
    quality = _calibration_quality(calibration, labels)

    # Assert
    assert quality["ece"] == 0.1
    assert quality["brier"] == 0.1
    assert quality["labeled"] == 2


def test_kappa_perfecto_con_clases_balanceadas() -> None:
    # Arrange: 2 aciertos Fake y 2 aciertos Real, sin desbalance.
    agreement, total, human_fake, model_fake = 4, 4, 2, 2

    # Act
    kappa = _kappa(agreement, total, human_fake, model_fake)

    # Assert
    assert kappa == 1.0


def test_kappa_indefinido_si_todo_es_una_clase() -> None:
    # Arrange: ambas partes dicen Fake en todos los casos.
    agreement, total, human_fake, model_fake = 3, 3, 3, 3

    # Act
    kappa = _kappa(agreement, total, human_fake, model_fake)

    # Assert
    assert kappa is None


def test_payload_de_revisor_normaliza_tasas() -> None:
    # Arrange
    rows = [
        {
            "email": "a@example.com",
            "name": "Ana",
            "labeled": 4,
            "agreement": 3,
            "overrides": 1,
            "fake": 3,
            "model_fake": 2,
            "low_confidence": 1,
            "mean_score": 0.5,
            "mean_override_score": 0.2,
            "confirmed": 1,
            "rejected": 1,
            "pending": 2,
            "avg_decision_seconds": 120.0,
        }
    ]

    # Act
    reviewers = _reviewers_payload(rows)
    summary = _reviewer_summary(reviewers)

    # Assert
    reviewer = reviewers[0]
    assert reviewer["agreement_rate"] == 0.75
    assert reviewer["override_rate"] == 0.25
    assert reviewer["kappa"] == 0.5
    assert reviewer["audit_confirmation_rate"] == 0.5
    assert summary["labeled"] == 4
    assert summary["small_sample"] is True


def test_threshold_summary_compara_operativo_y_congelado() -> None:
    # Arrange
    frozen = {"available": True, "threshold": 0.939982}

    # Act
    summary = threshold_summary(0.5, frozen)

    # Assert
    assert summary == {"active": 0.5, "frozen": 0.939982, "consistent": False}


def test_threshold_summary_sin_reporte_no_afirma_consistencia() -> None:
    # Arrange
    frozen = {"available": False, "path": "reports/test_frozen.json"}

    # Act
    summary = threshold_summary(0.5, frozen)

    # Assert
    assert summary["frozen"] is None
    assert summary["consistent"] is None


def test_reporte_congelado_marca_muestra_insuficiente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: reporte con solo 3 casos de test.
    monkeypatch.chdir(tmp_path)
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "test_frozen.json").write_text(
        json.dumps(
            {
                "threshold": 0.94,
                "calibrated_on": "val",
                "feasible": True,
                "test": {
                    "total": 3,
                    "recall_fake": 0.0,
                    "fpr_real": 0.0,
                    "accuracy": 0.666667,
                    "confusion_matrix": {
                        "true_positive": 0,
                        "false_negative": 1,
                        "false_positive": 0,
                        "true_negative": 2,
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # Act
    frozen = _frozen_report()

    # Assert
    assert frozen["available"] is True
    assert frozen["sample_size"] == 3
    assert frozen["minimum_sample"] == MINIMUM_METRIC_SAMPLE
    assert frozen["conclusive"] is False


def test_reporte_congelado_concluyente_con_muestra_suficiente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.chdir(tmp_path)
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "test_frozen.json").write_text(
        json.dumps(
            {
                "threshold": 0.5,
                "test": {
                    "total": MINIMUM_METRIC_SAMPLE,
                    "recall_fake": 0.8,
                    "fpr_real": 0.05,
                    "accuracy": 0.9,
                    "confusion_matrix": {},
                },
            }
        ),
        encoding="utf-8",
    )

    # Act
    frozen = _frozen_report()

    # Assert
    assert frozen["conclusive"] is True
