"""Prueba de contrato del registro auditable contra el esquema JSON."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from deteccion_imagenes_antifraude.entities import Evaluation

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "specs"
    / "001-real-fake-scoring"
    / "contracts"
    / "result.schema.json"
)

_JSON_TYPES = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "object": dict,
}


def _load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _assert_type(value: Any, expected: str, field: str) -> None:
    python_type = _JSON_TYPES[expected]
    if expected == "integer" and isinstance(value, bool):
        raise AssertionError(f"{field}: se esperaba integer, llego bool")
    assert isinstance(value, python_type), f"{field}: se esperaba {expected}"


def _validate(record: dict[str, Any], schema: dict[str, Any]) -> None:
    assert set(record) == set(schema["required"]), "campos del registro no coinciden"
    for name, rules in schema["properties"].items():
        value = record[name]
        if "enum" in rules:
            assert value in rules["enum"], f"{name}: valor fuera del enum"
            continue
        if "type" in rules:
            _assert_type(value, rules["type"], name)
        if "minimum" in rules:
            assert value >= rules["minimum"], f"{name}: bajo el minimo"
        if "maximum" in rules:
            assert value <= rules["maximum"], f"{name}: sobre el maximo"
        if "pattern" in rules:
            assert re.fullmatch(rules["pattern"], value), f"{name}: no cumple patron"
        if "minLength" in rules:
            assert len(value) >= rules["minLength"], f"{name}: demasiado corto"


def _build_evaluation() -> Evaluation:
    return Evaluation(
        image_hash="a" * 64,
        label="fake",
        score=0.87,
        model_version="king1oo1/deepfake-model@abc123",
        threshold=0.5,
        source="local",
        low_confidence=False,
        recommendation="review_priority",
        created_at=datetime(2026, 12, 4, 12, 0, tzinfo=UTC),
        retention_days=365,
    )


def test_el_registro_cumple_el_esquema_del_contrato() -> None:
    # Arrange
    schema = _load_schema()
    record = _build_evaluation().as_record()

    # Act
    _validate(record, schema)

    # Assert
    assert record["label"] == "fake"


def test_el_registro_es_serializable_a_json() -> None:
    # Arrange
    record = _build_evaluation().as_record()

    # Act
    serialized = json.dumps(record, ensure_ascii=False)

    # Assert
    assert json.loads(serialized) == record
    assert record["created_at"].endswith("Z")
