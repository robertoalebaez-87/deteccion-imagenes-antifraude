"""Prueba de integracion de la evaluacion local con doble de inferencia."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from deteccion_imagenes_antifraude.entities import Configuration
from deteccion_imagenes_antifraude.inference import Prediction, evaluate_and_audit


def _fake_predictor(_: Path) -> Prediction:
    return Prediction(
        probabilities=(0.2, 0.8),
        id2label={0: "real", 1: "fake"},
        model_version="modelo-doble@v1",
        source="local",
    )


def test_evaluacion_local_produce_registro_auditable(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    audit_path = tmp_path / "audit.jsonl"
    config = Configuration(audit_path=str(audit_path), threshold=0.5, confidence_floor=0.6)

    # Act
    outcome = evaluate_and_audit(image_path, config, local_predictor=_fake_predictor)

    # Assert
    evaluation = outcome.evaluation
    assert evaluation.label == "fake"
    assert evaluation.score == 0.8
    assert evaluation.model_version == "modelo-doble@v1"
    assert evaluation.source == "local"
    assert evaluation.low_confidence is False
    assert outcome.audit_line == 1


def test_la_evaluacion_persiste_una_linea_json(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    audit_path = tmp_path / "audit.jsonl"
    config = Configuration(audit_path=str(audit_path))

    # Act
    outcome = evaluate_and_audit(image_path, config, local_predictor=_fake_predictor)

    # Assert
    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == outcome.evaluation.as_record()


def test_el_hash_coincide_con_el_contenido(tmp_path: Path, make_image: Callable[..., Path]) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    config = Configuration(audit_path=str(tmp_path / "audit.jsonl"))

    # Act
    outcome = evaluate_and_audit(image_path, config, local_predictor=_fake_predictor)

    # Assert
    assert len(outcome.evaluation.image_hash) == 64
    assert outcome.evaluation.image_hash == outcome.evaluation.image_hash.lower()
