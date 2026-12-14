"""Pruebas de la consistencia documental y del detector OCR.

El motor OCR real no se usa en estas pruebas: se inyecta un doble para poder
verificar las reglas y los estados del detector de forma determinista.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from deteccion_imagenes_antifraude.domain.detection import DetectionContext
from deteccion_imagenes_antifraude.domain.enums import DetectionStatus
from deteccion_imagenes_antifraude.services.detectors import DocumentConsistencyDetector
from deteccion_imagenes_antifraude.services.document_service import (
    check_document,
    parse_amount,
)
from deteccion_imagenes_antifraude.services.ocr_service import OcrLine, OcrResult


class _FakeOcr:
    """Doble del servicio OCR con un resultado fijo."""

    available = True

    def __init__(self, result: OcrResult | None) -> None:
        self._result = result

    def extract(self, path: Path) -> OcrResult | None:
        return self._result


def _context(tmp_path: Path) -> DetectionContext:
    return DetectionContext(
        image_path=tmp_path / "documento.png",
        evaluation=SimpleNamespace(),
        metadata={},
    )


def _ocr(text: str, confidence: float = 0.9) -> OcrResult:
    lines = tuple(OcrLine(text=line, confidence=confidence) for line in text.splitlines())
    return OcrResult(text=text, lines=lines, confidence=confidence, engine="fake")


def test_parse_amount_acepta_ambos_estilos() -> None:
    assert parse_amount("1.234,56") == 1234.56
    assert parse_amount("1,234.56") == 1234.56
    assert parse_amount("120.000") == 120000.0
    assert parse_amount("120,00") == 120.0


def test_totales_contradictorios_generan_hallazgo() -> None:
    # Arrange
    text = "Subtotal: $100.000\nTotal: $120.000\nTotal a pagar: $130.000"

    # Act
    report = check_document(text)

    # Assert
    codes = {item["code"] for item in report["findings"]}
    assert "totals_conflict" in codes
    assert report["totals"] == [120000.0, 130000.0]
    assert report["risk"] >= 0.5


def test_totales_consistentes_no_generan_hallazgo() -> None:
    report = check_document("Total: $120.000\nTotal a pagar: $120.000")

    assert "totals_conflict" not in {item["code"] for item in report["findings"]}


def test_fecha_futura_genera_hallazgo() -> None:
    report = check_document("Fecha de emision: 01/01/2999")

    assert "future_date" in {item["code"] for item in report["findings"]}


def test_campos_repetidos_con_valores_distintos() -> None:
    report = check_document("NIT: 123\nNIT: 456")

    assert "duplicate_fields" in {item["code"] for item in report["findings"]}


def test_detector_marca_sospechoso_con_ocr_inyectado(tmp_path: Path) -> None:
    # Arrange
    ocr = _FakeOcr(_ocr("Total: $120.000\nTotal a pagar: $130.000"))
    detector = DocumentConsistencyDetector(ocr=ocr)  # type: ignore[arg-type]

    # Act
    signal = detector.detect(_context(tmp_path))

    # Assert
    assert signal.status is DetectionStatus.SUSPICIOUS
    assert signal.score is not None and signal.score > 0
    assert signal.evidence


def test_detector_declara_no_disponible_sin_motor(tmp_path: Path) -> None:
    detector = DocumentConsistencyDetector(ocr=_FakeOcr(None))  # type: ignore[arg-type]

    signal = detector.detect(_context(tmp_path))

    assert signal.status is DetectionStatus.NOT_AVAILABLE


def test_detector_no_aplica_sin_texto(tmp_path: Path) -> None:
    detector = DocumentConsistencyDetector(ocr=_FakeOcr(_ocr("")))  # type: ignore[arg-type]

    signal = detector.detect(_context(tmp_path))

    assert signal.status is DetectionStatus.NOT_APPLICABLE


def test_detector_inconclusivo_con_baja_confianza(tmp_path: Path) -> None:
    ocr = _FakeOcr(_ocr("Total: $120.000\nTotal a pagar: $130.000", confidence=0.3))
    detector = DocumentConsistencyDetector(ocr=ocr)  # type: ignore[arg-type]

    signal = detector.detect(_context(tmp_path))

    assert signal.status is DetectionStatus.INCONCLUSIVE
