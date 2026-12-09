"""Pruebas unitarias de auditoria: hash, registro y reconstruccion."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from deteccion_imagenes_antifraude.audit import (
    append_record,
    detect_image_format,
    hash_image,
    read_records,
)
from deteccion_imagenes_antifraude.entities import Configuration, Evaluation
from deteccion_imagenes_antifraude.errors import InvalidInputError


def _save_image(path: Path, image_format: str) -> None:
    Image.new("RGB", (16, 16), color=(10, 120, 200)).save(path, format=image_format)


def _evaluation(**overrides: object) -> Evaluation:
    values: dict[str, object] = {
        "image_hash": "b" * 64,
        "label": "real",
        "score": 0.25,
        "model_version": "modelo@v2",
        "threshold": 0.5,
        "source": "local",
        "low_confidence": True,
        "recommendation": "standard_flow",
        "created_at": datetime(2026, 12, 4, 9, 30, tzinfo=UTC),
        "retention_days": 365,
    }
    values.update(overrides)
    return Evaluation(**values)


def test_hash_image_corresponde_al_sha256_del_contenido(tmp_path: Path) -> None:
    # Arrange
    image_path = tmp_path / "muestra.png"
    _save_image(image_path, "PNG")
    expected = hashlib.sha256(image_path.read_bytes()).hexdigest()

    # Act
    digest = hash_image(image_path)

    # Assert
    assert digest == expected
    assert len(digest) == 64


@pytest.mark.parametrize(("image_format", "expected"), [("PNG", "png"), ("JPEG", "jpeg")])
def test_detect_image_format_reconoce_formatos_soportados(
    tmp_path: Path, image_format: str, expected: str
) -> None:
    # Arrange
    image_path = tmp_path / f"muestra.{expected}"
    _save_image(image_path, image_format)

    # Act
    detected = detect_image_format(image_path)

    # Assert
    assert detected == expected


def test_detect_image_format_rechaza_formato_no_soportado(tmp_path: Path) -> None:
    # Arrange
    image_path = tmp_path / "muestra.bmp"
    _save_image(image_path, "BMP")

    # Act / Assert
    with pytest.raises(InvalidInputError):
        detect_image_format(image_path)


def test_append_record_agrega_lineas_consecutivas(tmp_path: Path) -> None:
    # Arrange
    audit_path = tmp_path / "audit.jsonl"
    first = _evaluation()
    second = _evaluation(created_at=datetime(2026, 12, 4, 10, 0, tzinfo=UTC))

    # Act
    first_line = append_record(audit_path, first)
    second_line = append_record(audit_path, second)

    # Assert
    assert (first_line, second_line) == (1, 2)
    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0]) == first.as_record()
    assert json.loads(lines[1]) == second.as_record()


@pytest.mark.skipif(os.name != "posix", reason="permisos POSIX")
def test_append_record_limita_permisos_del_archivo(tmp_path: Path) -> None:
    # Arrange
    audit_path = tmp_path / "audit.jsonl"

    # Act
    append_record(audit_path, _evaluation())

    # Assert
    assert (audit_path.stat().st_mode & 0o777) == 0o600


def test_append_record_cierra_una_linea_truncada(tmp_path: Path) -> None:
    # Arrange
    audit_path = tmp_path / "audit.jsonl"
    audit_path.write_text('{"image_hash": "truncado"', encoding="utf-8")

    # Act
    line_number = append_record(audit_path, _evaluation())

    # Assert
    assert line_number == 2
    assert len(read_records(audit_path)) == 1


def test_read_records_reconstruye_la_evaluacion(tmp_path: Path) -> None:
    # Arrange
    audit_path = tmp_path / "audit.jsonl"
    original = _evaluation()
    append_record(audit_path, original)

    # Act
    records = read_records(audit_path)

    # Assert
    assert list(records) == [original]


def test_read_records_ignora_lineas_invalidas(tmp_path: Path) -> None:
    # Arrange
    audit_path = tmp_path / "audit.jsonl"
    valid = _evaluation()
    append_record(audit_path, valid)
    with audit_path.open("a", encoding="utf-8") as handle:
        handle.write('{"parcial": tru')
        handle.write("\n")
        handle.write(json.dumps(valid.as_record()) + "\n")

    # Act
    records = read_records(audit_path)

    # Assert
    assert len(records) == 2


def test_read_records_de_archivo_inexistente_es_vacio(tmp_path: Path) -> None:
    # Arrange / Act
    records = read_records(tmp_path / "no-existe.jsonl")

    # Assert
    assert list(records) == []


def test_retencion_por_defecto_y_en_el_registro(tmp_path: Path) -> None:
    # Arrange
    config = Configuration()
    audit_path = tmp_path / "audit.jsonl"

    # Act
    line_number = append_record(audit_path, _evaluation(retention_days=config.retention_days))

    # Assert
    assert config.retention_days == 365
    assert line_number == 1
    assert read_records(audit_path)[0].retention_days == 365
