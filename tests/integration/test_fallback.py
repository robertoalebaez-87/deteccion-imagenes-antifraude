"""Pruebas de integracion del respaldo externo opt-in (FR-011)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude import cli, inference
from deteccion_imagenes_antifraude.entities import Configuration
from deteccion_imagenes_antifraude.errors import SourcesUnavailableError
from deteccion_imagenes_antifraude.inference import (
    Prediction,
    evaluate_and_audit,
)


def _external_prediction() -> Prediction:
    return Prediction(
        probabilities=(0.1, 0.9),
        id2label={0: "real", 1: "fake"},
        model_version="respaldo@v1",
        source="external",
    )


def test_sin_respaldo_no_se_contacta_la_fuente_externa(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    config = Configuration(audit_path=str(tmp_path / "audit.jsonl"))
    calls: list[str] = []

    def local_fails(_: Path) -> Prediction:
        raise RuntimeError("modelo local no disponible")

    def external_spy(_: Path, __: str) -> Prediction:
        calls.append("external")
        return _external_prediction()

    # Act / Assert
    with pytest.raises(SourcesUnavailableError) as excinfo:
        evaluate_and_audit(
            image_path,
            config,
            local_predictor=local_fails,
            external_predictor=external_spy,
        )
    assert excinfo.value.exit_code == 3
    assert calls == []
    assert not (tmp_path / "audit.jsonl").exists()


def test_con_respaldo_habilitado_marca_source_external(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    config = Configuration(audit_path=str(tmp_path / "audit.jsonl"), external_fallback=True)
    monkeypatch.setenv("HF_TOKEN", "token-de-prueba")
    received: list[str] = []

    def local_fails(_: Path) -> Prediction:
        raise RuntimeError("modelo local no disponible")

    def external_ok(_: Path, token: str) -> Prediction:
        received.append(token)
        return _external_prediction()

    # Act
    outcome = evaluate_and_audit(
        image_path,
        config,
        local_predictor=local_fails,
        external_predictor=external_ok,
    )

    # Assert
    assert outcome.evaluation.source == "external"
    assert outcome.evaluation.label == "fake"
    assert received == ["token-de-prueba"]


def test_respaldo_sin_token_falla_con_codigo_3(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    config = Configuration(audit_path=str(tmp_path / "audit.jsonl"), external_fallback=True)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    def local_fails(_: Path) -> Prediction:
        raise RuntimeError("modelo local no disponible")

    # Act / Assert
    with pytest.raises(SourcesUnavailableError):
        evaluate_and_audit(image_path, config, local_predictor=local_fails)


def test_cli_sin_allow_external_devuelve_3(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    audit_path = tmp_path / "audit.jsonl"

    def local_fails(_: Path) -> Prediction:
        raise RuntimeError("modelo local no disponible")

    def external_must_not_run(_: Path, __: str) -> Prediction:
        raise AssertionError("no deberia contactarse la fuente externa")

    monkeypatch.setattr(inference, "_predict_local", local_fails)
    monkeypatch.setattr(inference, "_predict_external", external_must_not_run)

    # Act
    code = cli.main(
        ["evaluate", str(image_path), "--audit-path", str(audit_path), "--format", "json"]
    )

    # Assert
    assert code == 3
    assert not audit_path.exists()


def test_cli_con_allow_external_usa_el_respaldo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    make_image(image_path)
    audit_path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("HF_TOKEN", "token-de-prueba")

    def local_fails(_: Path) -> Prediction:
        raise RuntimeError("modelo local no disponible")

    def external_ok(_: Path, __: str) -> Prediction:
        return _external_prediction()

    monkeypatch.setattr(inference, "_predict_local", local_fails)
    monkeypatch.setattr(inference, "_predict_external", external_ok)

    # Act
    code = cli.main(
        [
            "evaluate",
            str(image_path),
            "--audit-path",
            str(audit_path),
            "--format",
            "json",
            "--allow-external",
        ]
    )

    # Assert
    assert code == 0
    assert '"source": "external"' in audit_path.read_text(encoding="utf-8")
