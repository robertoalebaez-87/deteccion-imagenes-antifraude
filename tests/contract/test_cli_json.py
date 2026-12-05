"""Prueba de contrato de la salida JSON de la CLI."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude import cli
from deteccion_imagenes_antifraude.entities import Evaluation, EvaluationOutcome

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "specs"
    / "001-real-fake-scoring"
    / "contracts"
    / "result.schema.json"
)


def _load_schema() -> dict[str, object]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _validate_against_schema(record: dict[str, object]) -> None:
    schema = _load_schema()
    assert set(record) == set(schema["required"])
    properties = schema["properties"]
    for name, rules in properties.items():
        value = record[name]
        if "enum" in rules:
            assert value in rules["enum"], f"{name} fuera del enum"
        if "minimum" in rules:
            assert value >= rules["minimum"], f"{name} por debajo del minimo"
        if "maximum" in rules:
            assert value <= rules["maximum"], f"{name} por encima del maximo"
        if "pattern" in rules:
            assert re.fullmatch(rules["pattern"], value), f"{name} no cumple el patron"


def _evaluation() -> Evaluation:
    return Evaluation(
        image_hash="c" * 64,
        label="fake",
        score=0.91,
        model_version="modelo@v3",
        threshold=0.5,
        source="local",
        low_confidence=False,
        recommendation="review_priority",
        created_at=datetime(2026, 12, 4, 11, 0, tzinfo=UTC),
        retention_days=365,
    )


def test_salida_json_cumple_el_contrato(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # Arrange
    outcome = EvaluationOutcome(evaluation=_evaluation(), audit_line=4)
    monkeypatch.setattr(cli, "evaluate_and_audit", lambda *_args, **_kwargs: outcome)

    # Act
    code = cli.main(["evaluate", "cualquiera.png", "--format", "json"])

    # Assert
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    record = json.loads(captured.out)
    _validate_against_schema(record)
    assert record["label"] == "fake"
    assert len(captured.out.strip().splitlines()) == 1


def test_error_json_va_a_stderr_sin_resultado(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # Arrange
    missing = tmp_path / "no-existe.png"

    # Act
    code = cli.main(
        [
            "evaluate",
            str(missing),
            "--format",
            "json",
            "--audit-path",
            str(tmp_path / "audit.jsonl"),
        ]
    )

    # Assert
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    payload = json.loads(captured.err)
    assert payload["code"] == 2
    assert payload["error"]
    assert not (tmp_path / "audit.jsonl").exists()


def test_umbral_fuera_de_rango_es_error_de_configuracion(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # Arrange
    image_path = tmp_path / "imagen.png"
    image_path.write_bytes(b"no importa")

    # Act
    code = cli.main(
        [
            "evaluate",
            str(image_path),
            "--threshold",
            "1.5",
            "--format",
            "json",
            "--audit-path",
            str(tmp_path / "audit.jsonl"),
        ]
    )

    # Assert
    captured = capsys.readouterr()
    assert code == 4
    assert captured.out == ""
    assert json.loads(captured.err)["code"] == 4
