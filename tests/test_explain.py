"""Pruebas de la explicacion legible de una evaluacion."""

from __future__ import annotations

from datetime import UTC, datetime

from deteccion_imagenes_antifraude.entities import Evaluation
from deteccion_imagenes_antifraude.explain import explain_evaluation


def _evaluation(**overrides: object) -> Evaluation:
    data: dict[str, object] = {
        "image_hash": "a" * 64,
        "label": "fake",
        "score": 0.87,
        "model_version": "king1oo1/deepfake-model",
        "threshold": 0.5,
        "source": "local",
        "low_confidence": False,
        "recommendation": "review_priority",
        "created_at": datetime(2026, 12, 5, 18, 30, tzinfo=UTC),
        "retention_days": 365,
    }
    data.update(overrides)
    return Evaluation(**data)  # type: ignore[arg-type]


def test_fake_por_encima_del_umbral() -> None:
    # Arrange
    evaluation = _evaluation()

    # Act
    result = explain_evaluation(evaluation)

    # Assert
    assert result["summary"] == "El modelo favorece la clase fake: score 0.87 >= tau 0.50."
    assert result["margin"] == 0.37
    assert any("87.0%" in reason for reason in result["reasons"])


def test_real_con_baja_confianza_y_fuente_externa() -> None:
    # Arrange
    evaluation = _evaluation(
        label="real",
        score=0.38,
        low_confidence=True,
        source="external",
        recommendation="standard_flow",
    )

    # Act
    result = explain_evaluation(evaluation)
    reasons = "\n".join(result["reasons"])

    # Assert
    assert "clase real" in result["summary"]
    assert "no es concluyente" in reasons
    assert "Space externo" in reasons


def test_la_etiqueta_depende_del_umbral() -> None:
    # Arrange: con tau=0.9 un score de 0.7 se etiqueta real; con 0.50 seria fake.
    evaluation = _evaluation(label="real", score=0.7, threshold=0.9)

    # Act
    result = explain_evaluation(evaluation)

    # Assert
    assert result["label_at_default_threshold"] == "fake"
    assert any("tau=0.50" in reason and "fake" in reason for reason in result["reasons"])


def test_sin_saliencia_no_promete_mapa_de_calor() -> None:
    # Arrange / Act
    result = explain_evaluation(_evaluation(), has_saliency=False)

    # Assert
    assert not any("mapa de calor" in reason.lower() for reason in result["reasons"])
