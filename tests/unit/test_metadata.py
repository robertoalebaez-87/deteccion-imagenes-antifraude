"""Metadatos de imagen serializables y persistencia tolerante a tipos externos."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, PngImagePlugin, TiffImagePlugin

from deteccion_imagenes_antifraude.repositories.case_repository import _dump
from deteccion_imagenes_antifraude.services.metadata_service import analyze_metadata


def test_dpi_exif_racional_se_normaliza_y_serializa(tmp_path: Path) -> None:
    # Arrange: XResolution/YResolution EXIF hacen que PIL exponga IFDRational.
    path = tmp_path / "dpi-exif.jpg"
    exif = Image.Exif()
    exif[282] = 480  # XResolution
    exif[283] = 480  # YResolution
    exif[296] = 2  # ResolutionUnit: pulgadas
    Image.new("RGB", (320, 240), (10, 20, 30)).save(path, format="JPEG", exif=exif)

    # Act
    metadata = analyze_metadata(path)

    # Assert
    assert metadata["dpi"] == [480.0, 480.0]
    assert json.loads(json.dumps(metadata))["dpi"] == [480.0, 480.0]


def test_fechas_exif_inconsistentes_generan_alerta(tmp_path: Path) -> None:
    # Arrange: la fecha original difiere un mes de la ultima modificacion.
    path = tmp_path / "fechas.jpg"
    exif = Image.Exif()
    exif[306] = "2024:02:01 10:00:00"  # DateTime (modificacion)
    exif[36867] = "2024:01:01 10:00:00"  # DateTimeOriginal (captura)
    Image.new("RGB", (320, 240), (10, 20, 30)).save(path, format="JPEG", exif=exif)

    # Act
    metadata = analyze_metadata(path)

    # Assert
    assert "exif_date_mismatch" in {flag["code"] for flag in metadata["flags"]}


def test_credenciales_c2pa_se_detectan_y_se_informan(tmp_path: Path) -> None:
    # Arrange: un PNG con un chunk de texto que declara procedencia C2PA.
    path = tmp_path / "procedencia.png"
    info = PngImagePlugin.PngInfo()
    info.add_itxt("c2pa", '{"claim_generator": "demo"}')
    Image.new("RGB", (64, 64), (200, 10, 10)).save(path, format="PNG", pnginfo=info)

    # Act
    metadata = analyze_metadata(path)

    # Assert
    assert metadata["c2pa_present"] is True
    assert "c2pa_present" in {flag["code"] for flag in metadata["flags"]}


def test_dump_persiste_racionales_como_float() -> None:
    # Arrange
    payload = {"dpi": TiffImagePlugin.IFDRational(480, 1)}

    # Act
    stored = json.loads(_dump(payload))

    # Assert
    assert stored == {"dpi": 480.0}
