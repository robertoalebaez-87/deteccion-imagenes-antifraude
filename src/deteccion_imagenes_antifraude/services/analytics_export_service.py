"""Exportaciones ejecutivas: CSV, Excel y PDF.

Los reportes son una fotografia del periodo filtrado. El PDF resume KPIs,
riesgo y calidad del modelo; el Excel agrega hojas de detalle por caso y por
riesgo; el CSV conserva una fila por caso para integrarse con otras herramientas.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ..domain.clock import to_iso, utc_now

_MARGIN = 14.0
_PAGE_WIDTH = 210.0
_CONTENT_WIDTH = _PAGE_WIDTH - 2 * _MARGIN
_INK = (22, 24, 28)
_MUTED = (109, 113, 120)
_RULE = (225, 219, 208)
_ACCENT = (139, 26, 40)

_CASE_COLUMNS = (
    "caso",
    "creado",
    "estado",
    "riesgo",
    "resultado_modelo",
    "score",
    "umbral",
    "baja_confianza",
    "modelo",
    "formato",
    "fuente",
    "procedencia",
    "asignado",
    "correo_responsable",
    "clasificacion_humana",
    "validacion_auditor",
    "cerrado_en",
    "latencia_ms",
    "hash_sha256",
    "archivo",
)


class AnalyticsExportService:
    """Construye archivos descargables a partir de los agregados analiticos."""

    def export_csv(self, rows: list[dict[str, Any]]) -> bytes:
        buffer = io.StringIO()
        writer = csv.DictWriter(
            buffer, fieldnames=list(_CASE_COLUMNS), extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)
        return ("\ufeff" + buffer.getvalue()).encode("utf-8")

    def export_xlsx(
        self,
        *,
        overview: dict[str, Any],
        risk: dict[str, Any],
        model: dict[str, Any],
        rows: list[dict[str, Any]],
        generated_by: str = "",
    ) -> bytes:
        workbook = Workbook()
        summary = workbook.active
        summary.title = "Resumen"
        _sheet_summary(summary, overview, generated_by)
        _sheet_cases(workbook.create_sheet("Casos"), rows)
        _sheet_risk(workbook.create_sheet("Riesgo"), risk)
        _sheet_model(workbook.create_sheet("Modelo IA"), model)
        _sheet_trends(workbook.create_sheet("Tendencias"), overview)
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    def export_pdf(
        self,
        *,
        overview: dict[str, Any],
        risk: dict[str, Any],
        model: dict[str, Any],
        rows: list[dict[str, Any]],
        generated_by: str = "",
        title: str = "Reporte ejecutivo antifraude",
    ) -> bytes:
        pdf = _ExecutivePDF(title=title, generated_by=generated_by)
        pdf.alias_nb_pages()
        pdf.add_page()
        pdf.section("Resumen ejecutivo")
        pdf.summary_grid(overview)
        pdf.section("Distribución de riesgo")
        pdf.risk_table(risk)
        pdf.section("Calidad del modelo")
        pdf.model_block(model)
        pdf.section("Casos del periodo")
        pdf.cases_table(rows, limit=250)
        payload = pdf.output()
        return bytes(payload)


# ------------------------------------------------------------------ excel
def _sheet_summary(sheet: Any, overview: dict[str, Any], generated_by: str) -> None:
    kpis = overview.get("kpis", {})
    sheet.append(["Reporte ejecutivo antifraude"])
    sheet["A1"].font = Font(size=16, bold=True, color="8B1A28")
    sheet.append(["Generado", to_iso(utc_now())])
    sheet.append(["Usuario", generated_by or "plataforma"])
    filters = overview.get("filters", {})
    sheet.append(
        [
            "Periodo",
            f"{filters.get('date_from') or 'inicio'} a {filters.get('date_to') or 'hoy'}",
        ]
    )
    sheet.append([])
    sheet.append(["Indicador", "Valor"])
    for cell in sheet[6]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="8B1A28")
    indicators = [
        ("Casos analizados", kpis.get("total")),
        ("Casos Fake", kpis.get("fake")),
        ("Casos Real", kpis.get("real")),
        ("Casos críticos", kpis.get("critical")),
        ("Casos abiertos", kpis.get("open")),
        ("Cierres definitivos", kpis.get("definitive")),
        ("Baja confianza", kpis.get("low_confidence")),
        ("Pendientes de auditoría", kpis.get("pending_validation")),
        ("Score promedio", kpis.get("avg_score")),
        ("Tasa Fake", _pct(kpis.get("fake_rate"))),
        ("Tasa crítica", _pct(kpis.get("critical_rate"))),
        ("Cobertura de etiquetas", _pct(kpis.get("label_coverage"))),
        ("Latencia media (ms)", kpis.get("avg_latency_ms")),
    ]
    for label, value in indicators:
        sheet.append([label, value])
    sheet.column_dimensions["A"].width = 32
    sheet.column_dimensions["B"].width = 34
    sheet.append([])
    sheet.append(["Distribución de riesgo", "Casos", "Participación"])
    header_row = sheet.max_row
    for cell in sheet[header_row]:
        cell.font = Font(bold=True)
    distribution = overview.get("risk_distribution", {})
    for key, item in distribution.items():
        sheet.append([item.get("label", key), item.get("total", 0), _pct(item.get("share"))])


def _sheet_cases(sheet: Any, rows: list[dict[str, Any]]) -> None:
    headers = [_header(key) for key in _CASE_COLUMNS]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="8B1A28")
    for row in rows:
        sheet.append([row.get(key, "") for key in _CASE_COLUMNS])
    for index, key in enumerate(_CASE_COLUMNS, start=1):
        width = 18 if key in {"hash_sha256", "archivo", "caso"} else 14
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def _sheet_risk(sheet: Any, risk: dict[str, Any]) -> None:
    totals = risk.get("totals", {})
    sheet.append(["Indicador de riesgo", "Valor"])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="8B1A28")
    for key in (
        "total",
        "critical",
        "high",
        "medium",
        "low",
        "low_confidence",
        "pending_validation",
        "uncertain",
        "uncertainty_rate",
        "critical_rate",
    ):
        value = totals.get(key)
        sheet.append([_header(key), _pct(value) if key.endswith("rate") else value])
    sheet.append([])
    sheet.append(["Riesgo", "Estado", "Casos"])
    header_row = sheet.max_row
    for cell in sheet[header_row]:
        cell.font = Font(bold=True)
    cells = risk.get("matrix", {}).get("cells", [])
    for cell in cells:
        if cell.get("total"):
            sheet.append([cell.get("risk_level"), cell.get("status"), cell.get("total")])
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 22
    sheet.column_dimensions["C"].width = 12


def _sheet_model(sheet: Any, model: dict[str, Any]) -> None:
    metrics = model.get("confusion", {}).get("metrics", {})
    sheet.append(["Métrica del modelo", "Valor"])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="8B1A28")
    for key in ("accuracy", "precision", "recall", "specificity", "f1", "error_rate"):
        sheet.append([_header(key), _pct(metrics.get(key))])
    coverage = model.get("coverage", {})
    sheet.append(["Casos etiquetados", coverage.get("labeled")])
    sheet.append(["Cobertura", _pct(coverage.get("label_rate"))])
    sheet.append([])
    sheet.append(["Tramo de score", "Casos", "Score medio", "Tasa Fake"])
    header_row = sheet.max_row
    for cell in sheet[header_row]:
        cell.font = Font(bold=True)
    for row in model.get("calibration", []):
        sheet.append(
            [
                row.get("bin"),
                row.get("total"),
                row.get("mean_score"),
                _pct(row.get("fake_rate")),
            ]
        )
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 14
    sheet.column_dimensions["C"].width = 16
    sheet.column_dimensions["D"].width = 16


def _sheet_trends(sheet: Any, overview: dict[str, Any]) -> None:
    sheet.append(["Serie diaria del periodo"])
    sheet["A1"].font = Font(size=13, bold=True, color="8B1A28")
    sheet.append(["Fecha", "Total", "Fake", "Real", "Críticos", "Baja confianza"])
    header_row = sheet.max_row
    for cell in sheet[header_row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="8B1A28")
    for row in overview.get("daily", []):
        sheet.append(
            [
                row.get("date") or row.get("day"),
                row.get("total"),
                row.get("fake"),
                row.get("real"),
                row.get("critical"),
                row.get("low_confidence"),
            ]
        )
    sheet.column_dimensions["A"].width = 14
    for index in range(2, 7):
        sheet.column_dimensions[get_column_letter(index)].width = 16


# ------------------------------------------------------------------ pdf
class _ExecutivePDF(FPDF):
    def __init__(self, *, title: str, generated_by: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.report_title = title
        self.generated_by = generated_by
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(_MARGIN, 14, _MARGIN)

    def header(self) -> None:
        self.set_font("Helvetica", "B", 8.5)
        self.set_text_color(*_ACCENT)
        self.cell(_CONTENT_WIDTH, 5, _text("ANTIFRAUDE - INTELIGENCIA OPERATIVA"))
        self.ln(7)
        self.set_draw_color(*_RULE)
        self.line(_MARGIN, self.get_y(), _PAGE_WIDTH - _MARGIN, self.get_y())
        self.ln(4)

    def footer(self) -> None:
        self.set_y(-16)
        self.set_draw_color(*_RULE)
        self.line(_MARGIN, self.get_y(), _PAGE_WIDTH - _MARGIN, self.get_y())
        self.set_y(-14)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*_MUTED)
        self.cell(
            _CONTENT_WIDTH - 20,
            4,
            _text(f"Documento confidencial - {self.report_title}"),
        )
        self.cell(20, 4, f"{self.page_no()}/{self.alias_nb_pages()}", align="R")

    def section(self, title: str) -> None:
        if self.get_y() > 250:
            self.add_page()
        self.ln(2)
        self.set_font("Helvetica", "B", 10.5)
        self.set_text_color(*_INK)
        self.cell(_CONTENT_WIDTH, 6, _text(title))
        self.ln(7)

    def summary_grid(self, overview: dict[str, Any]) -> None:
        kpis = overview.get("kpis", {})
        filters = overview.get("filters", {})
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*_MUTED)
        period = (
            f"Periodo: {filters.get('date_from') or 'inicio'} a "
            f"{filters.get('date_to') or 'hoy'} | Generado por {self.generated_by or 'plataforma'}"
        )
        self.multi_cell(_CONTENT_WIDTH, 4.4, _text(period))
        self.ln(2)
        items = [
            ("Casos", kpis.get("total")),
            ("Fake", kpis.get("fake")),
            ("Real", kpis.get("real")),
            ("Críticos", kpis.get("critical")),
            ("Abiertos", kpis.get("open")),
            ("Definitivos", kpis.get("definitive")),
            ("Baja confianza", kpis.get("low_confidence")),
            ("Pend. auditoría", kpis.get("pending_validation")),
            ("Score medio", _num(kpis.get("avg_score"), 2)),
            ("Tasa Fake", _pct(kpis.get("fake_rate"))),
            ("Tasa crítica", _pct(kpis.get("critical_rate"))),
            ("Etiquetado", _pct(kpis.get("label_coverage"))),
        ]
        columns = 4
        cell_width = _CONTENT_WIDTH / columns
        for index, (label, value) in enumerate(items):
            if index % columns == 0 and index:
                self.ln(17)
            x = _MARGIN + (index % columns) * cell_width
            y = self.get_y()
            self.set_draw_color(*_RULE)
            self.rect(x, y, cell_width - 2, 14)
            self.set_xy(x + 2, y + 1.5)
            self.set_font("Helvetica", "", 6.5)
            self.set_text_color(*_MUTED)
            self.cell(cell_width - 5, 4, _text(label.upper()))
            self.set_xy(x + 2, y + 5.5)
            self.set_font("Helvetica", "B", 13)
            self.set_text_color(*_INK)
            self.cell(cell_width - 5, 7, _text(value if value is not None else "-"))
        self.ln(20)

    def risk_table(self, risk: dict[str, Any]) -> None:
        distribution = risk.get("risk_distribution", {})
        self.set_font("Helvetica", "B", 7.5)
        self.set_fill_color(139, 26, 40)
        self.set_text_color(255, 255, 255)
        widths = (46, 30, 30, 74)
        labels = ("Nivel", "Casos", "Participación", "Lectura")
        for width, label in zip(widths, labels, strict=True):
            self.cell(width, 6, _text(label), border=0, fill=True)
        self.ln(6)
        self.set_text_color(*_INK)
        readings = {
            "critical": "Revisión inmediata",
            "high": "Prioridad alta",
            "medium": "Seguimiento",
            "low": "Monitoreo",
        }
        for key, item in distribution.items():
            self.set_font("Helvetica", "", 8)
            self.cell(widths[0], 5.5, _text(str(item.get("label", key))))
            self.cell(widths[1], 5.5, str(item.get("total", 0)))
            self.cell(widths[2], 5.5, _pct(item.get("share")))
            self.cell(widths[3], 5.5, _text(readings.get(key, "")))
            self.ln(5.5)
        self.ln(2)

    def model_block(self, model: dict[str, Any]) -> None:
        metrics = model.get("confusion", {}).get("metrics", {})
        coverage = model.get("coverage", {})
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*_INK)
        text = (
            f"Casos etiquetados: {coverage.get('labeled', 0)} de "
            f"{coverage.get('total', 0)} ({_pct(coverage.get('label_rate'))}). "
            f"Acuerdo con la decisión humana: {_pct(metrics.get('agreement_rate'))}. "
            f"Precisión Fake: {_pct(metrics.get('precision'))}; "
            f"exhaustividad: {_pct(metrics.get('recall'))}; "
            f"F1: {_pct(metrics.get('f1'))}."
        )
        self.multi_cell(_CONTENT_WIDTH, 4.6, _text(text))
        self.ln(2)
        for insight in model.get("insights", [])[:4]:
            self.set_x(_MARGIN + 2)
            self.multi_cell(_CONTENT_WIDTH - 2, 4.4, _text(f"- {insight}"))
        self.ln(2)

    def cases_table(self, rows: list[dict[str, Any]], *, limit: int = 250) -> None:
        columns = (
            ("caso", "Caso", 36),
            ("creado", "Creado", 25),
            ("riesgo", "Riesgo", 20),
            ("score", "Score", 15),
            ("estado", "Estado", 26),
            ("asignado", "Responsable", 40),
            ("clasificacion_humana", "Decisión", 20),
        )
        self.set_font("Helvetica", "B", 7)
        self.set_fill_color(139, 26, 40)
        self.set_text_color(255, 255, 255)
        for _, label, width in columns:
            self.cell(width, 5.5, _text(label), border=0, fill=True)
        self.ln(5.5)
        self.set_text_color(*_INK)
        for row in rows[:limit]:
            self.set_font("Helvetica", "", 6.8)
            for key, _, width in columns:
                value = row.get(key)
                if key == "creado" and value:
                    value = str(value)[:10]
                if key == "asignado" and not value:
                    value = "Sin asignar"
                self.cell(width, 5.2, _text(str(value if value not in (None, "") else "-"))[:38])
            self.ln(5.2)
        if len(rows) > limit:
            self.ln(2)
            self.set_font("Helvetica", "I", 7)
            self.set_text_color(*_MUTED)
            self.multi_cell(
                _CONTENT_WIDTH,
                4,
                _text(
                    f"Se muestran {limit} de {len(rows)} casos. "
                    "El archivo Excel incluye el detalle completo."
                ),
            )


# --------------------------------------------------------------- utilidades
def _header(key: str) -> str:
    return {
        "caso": "Caso",
        "creado": "Creado",
        "actualizado": "Actualizado",
        "estado": "Estado",
        "riesgo": "Riesgo",
        "resultado_modelo": "Resultado modelo",
        "score": "Score",
        "umbral": "Umbral",
        "baja_confianza": "Baja confianza",
        "modelo": "Modelo",
        "formato": "Formato",
        "fuente": "Fuente",
        "procedencia": "Procedencia",
        "asignado": "Asignado",
        "correo_responsable": "Correo responsable",
        "clasificacion_humana": "Clasificación humana",
        "validacion_auditor": "Validación auditor",
        "cerrado_en": "Cerrado en",
        "latencia_ms": "Latencia (ms)",
        "hash_sha256": "Hash SHA-256",
        "archivo": "Archivo",
        "total": "Total",
        "critical": "Críticos",
        "high": "Alto",
        "medium": "Medio",
        "low": "Bajo",
        "low_confidence": "Baja confianza",
        "pending_validation": "Pendientes de auditoría",
        "uncertain": "Cerca del umbral",
        "uncertainty_rate": "Tasa de incertidumbre",
        "critical_rate": "Tasa crítica",
        "accuracy": "Exactitud",
        "precision": "Precisión",
        "recall": "Exhaustividad",
        "specificity": "Especificidad",
        "f1": "F1",
        "error_rate": "Tasa de error",
    }.get(key, key)


def _text(value: object) -> str:
    raw = str(value)
    for old, new in (
        ("\u03c4", "tau"),
        ("\u2265", ">="),
        ("\u2264", "<="),
        ("\u00b7", "-"),
        ("\u2212", "-"),
        ("\u2013", "-"),
        ("\u2014", "-"),
        ("\u2026", "..."),
        ("\u2192", "->"),
        ("\u201c", '"'),
        ("\u201d", '"'),
        ("\u2018", "'"),
        ("\u2019", "'"),
        ("\u2022", "-"),
    ):
        raw = raw.replace(old, new)
    return raw.encode("latin-1", "replace").decode("latin-1")


def _pct(value: object) -> str:
    try:
        return f"{float(value) * 100:.1f} %"
    except (TypeError, ValueError):
        return "-"


def _num(value: object, digits: int = 0) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "-"


def filename(extension: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    return f"reporte-antifraude-{stamp}.{extension}"
