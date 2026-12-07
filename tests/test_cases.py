"""Pruebas de identidad de caso, prioridad y registro historico."""

from __future__ import annotations

import json
from pathlib import Path

from deteccion_imagenes_antifraude.cases import (
    append_note,
    case_id,
    filter_cases,
    load_audit,
    load_notes,
    notes_path_for,
    priority_for,
    summarize_metrics,
)


def _record(score: float, *, threshold: float = 0.5, label: str = "real") -> dict[str, object]:
    return {
        "image_hash": "a8a13ab6ab0ed8d9001328eaa25652a4c1bdff6f86eaa630d11a5f09fa96c6bb",
        "label": label,
        "score": score,
        "model_version": "king1oo1/deepfake-model",
        "threshold": threshold,
        "source": "local",
        "low_confidence": False,
        "recommendation": "review_priority" if label == "fake" else "standard_flow",
        "created_at": "2026-12-05T22:43:42.190615Z",
        "retention_days": 365,
    }


def _write_audit(path: Path, records: list[dict[str, object]]) -> None:
    lines = [json.dumps(record) for record in records]
    lines.insert(1, "esto no es json")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_case_id_es_determinista_y_unico_por_linea() -> None:
    # Arrange
    record = _record(0.87, label="fake")

    # Act
    first = case_id(record, 4)
    second = case_id(record, 4)
    other = case_id(record, 5)

    # Assert
    assert first == second == "C-20261205-A8A13A-0004"
    assert first != other


def test_prioridad_por_score_y_umbral() -> None:
    # Arrange / Act / Assert
    assert priority_for(0.95, 0.5) == "critical"
    assert priority_for(0.70, 0.5) == "high"
    assert priority_for(0.40, 0.5) == "medium"
    assert priority_for(0.10, 0.5) == "low"
    assert priority_for(0.20, 0.5, low_confidence=True) == "medium"


def test_load_audit_ignora_lineas_invalidas(tmp_path: Path) -> None:
    # Arrange
    audit = tmp_path / "audit.jsonl"
    _write_audit(audit, [_record(0.2), _record(0.9, label="fake")])

    # Act
    records = load_audit(audit)

    # Assert
    assert len(records) == 2
    assert records[0]["audit_line"] == 1
    assert records[1]["case_id"].endswith("-0003")
    assert records[1]["priority"] == "critical"


def test_filtros_por_score_etiqueta_y_fecha(tmp_path: Path) -> None:
    # Arrange
    audit = tmp_path / "audit.jsonl"
    _write_audit(audit, [_record(0.2), _record(0.9, label="fake")])
    records = load_audit(audit)

    # Act
    by_score = filter_cases(records, min_score=0.5)
    by_label = filter_cases(records, label="real")
    by_date = filter_cases(records, date_from="2027-01-01")

    # Assert
    assert len(by_score) == 1
    assert len(by_label) == 1
    assert by_date == []


def test_metricas_del_piloto(tmp_path: Path) -> None:
    # Arrange
    audit = tmp_path / "audit.jsonl"
    _write_audit(audit, [_record(0.2), _record(0.9, label="fake")])

    # Act
    summary = summarize_metrics(load_audit(audit), [100.0, 300.0])

    # Assert
    assert summary["cases"] == 2
    assert summary["fake"] == 1
    assert summary["real"] == 1
    assert summary["avg_latency_ms"] == 200.0
    assert summary["priority"]["critical"] == 1
    assert len(summary["score_bins"]) == 10
    assert summary["by_day"][0]["fake"] == 1


def test_observaciones_roundtrip_y_validacion(tmp_path: Path) -> None:
    # Arrange
    audit = tmp_path / "audit.jsonl"
    notes = notes_path_for(audit)

    # Act
    append_note(notes, "C-20261205-A8A13A-0004", "Revisar bordes del documento.")
    loaded = load_notes(notes)

    # Assert
    assert loaded["C-20261205-A8A13A-0004"][0]["note"] == "Revisar bordes del documento."


def test_observacion_vacia_es_invalida(tmp_path: Path) -> None:
    # Arrange
    notes = tmp_path / "notes.jsonl"

    # Act / Assert
    try:
        append_note(notes, "C-20261205-A8A13A-0004", "   ")
    except ValueError as error:
        assert "vacia" in str(error)
    else:
        raise AssertionError("se esperaba ValueError")
