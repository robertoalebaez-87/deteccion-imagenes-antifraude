"""Generacion del reporte PDF corporativo de un caso antifraude.

El documento es autocontenido y esta pensado para auditoria: identifica el caso,
reproduce la evidencia visual, explica el resultado en lenguaje claro, lista los
detectores, los metadatos, las observaciones y el historial de acciones.

La misma funcion atiende al endpoint heredado (`build_report_pdf(record, ...)`)
y al reporte enriquecido de la plataforma (metadata, detections, explanation,
history).
"""

from __future__ import annotations

import base64
import hashlib
import io
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from fpdf import FPDF

MARGIN = 14
PAGE_WIDTH = 210
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN
ACCENT = (139, 26, 40)
INK = (24, 26, 28)
MUTED = (98, 102, 106)
RULE = (214, 212, 204)
PAPER = (250, 250, 247)
HEADER = (20, 22, 25)

PRIORITY_LABELS = {
    "critical": "Critica",
    "high": "Alta",
    "medium": "Media",
    "low": "Baja",
}
RISK_COLORS = {
    "critical": (161, 26, 36),
    "high": (182, 90, 18),
    "medium": (154, 123, 16),
    "low": (47, 107, 79),
}
STATUS_LABELS = {
    "pending": "Pendiente de asignacion",
    "in_review": "En analisis (analista)",
    "escalated": "Escalado a supervisor",
    "closed": "Cerrado - pendiente de auditoria",
    "definitive": "Cierre definitivo (auditor)",
    "returned": "Devuelto para revision",
}
DETECTION_STATUS_LABELS = {
    "detected": "Detectado",
    "suspicious": "Sospechoso",
    "inconclusive": "Inconcluso",
    "not_detected": "No detectado",
    "not_available": "No disponible",
    "not_applicable": "No aplica",
}
SEVERITY_COLORS = {
    "high": (161, 26, 36),
    "warning": (182, 90, 18),
    "info": (47, 107, 79),
}


def _text(value: object) -> str:
    """Normaliza a latin-1: la fuente base no soporta tau ni otros simbolos."""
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


#: Campos inmutables que identifican la evidencia y el modelo.
_VERIFICATION_FIELDS = (
    "case_id",
    "image_hash",
    "model_version",
    "threshold",
    "audit_line",
)


def verification_code(record: Mapping[str, Any]) -> str:
    """Codigo corto y reproducible para cotejar un reporte con su caso.

    Se calcula solo con campos inmutables (evidencia, modelo, umbral y linea
    auditable), de modo que una reapertura o un cambio de decision no lo altera.
    """
    payload = "|".join(str(record.get(key, "")) for key in _VERIFICATION_FIELDS)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16].upper()


def _human_size(size: object) -> str:
    try:
        value = int(size)
    except (TypeError, ValueError):
        return "-"
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    return f"{value / (1024 * 1024):.1f} MB"


def _stamp(value: object) -> str:
    """Fecha ISO legible en UTC; si no se puede interpretar se conserva."""
    raw = str(value or "").strip()
    if not raw or raw in {"-", "None", "no aplica"}:
        return "-"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _fit_text(pdf: ReportPDF, text: object, width: float) -> str:
    """Recorta un texto para que quepa en ``width`` mm con la fuente actual."""
    value = _text(text)
    if pdf.get_string_width(value) <= width:
        return value
    suffix = "..."
    while value and pdf.get_string_width(value + suffix) > width:
        value = value[:-1]
    return f"{value}{suffix}" if value else suffix


class ReportPDF(FPDF):
    """A4 con pie de pagina institucional y numeracion."""

    def footer(self) -> None:
        self.set_y(-17)
        self.set_draw_color(*RULE)
        self.line(MARGIN, self.get_y(), PAGE_WIDTH - MARGIN, self.get_y())
        self.set_y(-15)
        self.set_font("Helvetica", "", 6.8)
        self.set_text_color(*MUTED)
        self.cell(CONTENT_WIDTH - 20, 4, _text("Documento confidencial - uso interno"))
        self.cell(20, 4, f"{self.page_no()}", align="R")


def build_report_pdf(
    record: dict[str, Any],
    image_bytes: bytes | None,
    heatmap: str | None,
    notes: list[dict[str, Any]] | None = None,
    *,
    metadata: dict[str, Any] | None = None,
    detections: dict[str, Any] | None = None,
    explanation: dict[str, Any] | None = None,
    history: list[dict[str, Any]] | None = None,
    related: list[dict[str, Any]] | None = None,
    logo_text: str = "ANTIFRAUDE",
    generated_by: str | None = None,
) -> bytes:
    """Construye el PDF completo del caso."""
    pdf = ReportPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(MARGIN, MARGIN, MARGIN)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_fill_color(*PAPER)
    pdf.rect(0, 0, PAGE_WIDTH, 297, "F")

    _header(pdf, record, logo_text)
    _case_strip(pdf, record)
    _summary_block(pdf, record)
    _score_scale(pdf, record)

    _section(pdf, "Resultado del modelo")
    _two_column(
        pdf,
        [
            ("Resultado del modelo", str(record.get("result_label") or record.get("label") or "-")),
            ("Score de sintesis", f"{float(record.get('score', 0)):.4f}"),
            ("Umbral tau", f"{float(record.get('threshold', 0.5)):.2f}"),
            ("Recomendacion", str(record.get("recommendation", "-"))),
            ("Baja confianza", "si" if record.get("low_confidence") else "no"),
            ("Fuente", str(record.get("source", "-"))),
            ("Modelo", str(record.get("model_version", "-"))),
            ("Linea del registro", f"#{record.get('audit_line', '-')} (audit.jsonl)"),
            ("Retencion", f"{record.get('retention_days', '-')} dias"),
            ("Latencia", _latency(record.get("latency_ms"))),
        ],
    )

    _section(pdf, "Identificacion digital")
    _hash_line(pdf, "SHA-256", str(record.get("image_hash") or "-"))
    _hash_line(
        pdf, "pHash (similitud visual)", str(record.get("perceptual_hash") or "no calculado")
    )
    _two_column(
        pdf,
        [
            ("Tipo de fuente", str(record.get("evidence_source_label") or "Archivo local")),
            ("Fecha de descarga", _stamp(record.get("downloaded_at"))),
            ("Nombre del archivo", str(record.get("image_filename") or "-")),
            ("Tamano", _human_size(record.get("image_size_bytes"))),
            ("Formato", str(record.get("image_format") or "-").upper()),
            ("Codigo de verificacion", verification_code(record)),
        ],
    )
    if record.get("source_url"):
        _hash_line(pdf, "URL original", str(record["source_url"]))

    _section(pdf, "Decision humana y validacion")
    _two_column(
        pdf,
        [
            ("Clasificacion", str(record.get("decision_label") or "sin clasificar")),
            (
                "Validacion del auditor",
                str(record.get("audit_validation_label") or "pendiente"),
            ),
            ("Decidido por", str(record.get("decision_by_name") or "-")),
            ("Validado por", str(record.get("audit_validated_by_name") or "-")),
            ("Fecha de decision", _stamp(record.get("decision_at"))),
            ("Fecha de validacion", _stamp(record.get("audit_validated_at"))),
            ("Rol que cerro", str(record.get("closed_by_role") or "-")),
            ("Nota de validacion", str(record.get("audit_validation_note") or "-")),
        ],
    )

    if explanation:
        _section(pdf, "Por que el modelo llego a este resultado")
        human = str(explanation.get("human_summary") or explanation.get("summary") or "")
        if human:
            _paragraph(pdf, human)
        signals = explanation.get("signals") or []
        if signals:
            _bullets(pdf, [str(item) for item in signals])
        factors = explanation.get("factors") or []
        if factors:
            pdf.ln(1)
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_text_color(*INK)
            pdf.cell(0, 4, _text("Factores considerados"), new_x="LMARGIN", new_y="NEXT")
            for factor in factors:
                label = str(factor.get("label", ""))
                value = str(factor.get("value", ""))
                detail = str(factor.get("detail", ""))
                _factor(pdf, label, value, detail)
        limitations = explanation.get("limitations") or []
        if limitations:
            pdf.ln(1)
            _note_box(pdf, "Limites del analisis: " + " ".join(str(item) for item in limitations))

    _section(pdf, "Evidencia visual")
    if pdf.get_y() > 190:
        pdf.add_page()
    top = pdf.get_y()
    half = (CONTENT_WIDTH - 6) / 2
    heat = _decode_data_url(heatmap)
    left_height = _image_block(pdf, image_bytes, "Imagen original", MARGIN, half, 72)
    pdf.set_xy(MARGIN + half + 6, top)
    right_height = _image_block(pdf, heat, "Mapa de calor (saliencia)", MARGIN + half + 6, half, 72)
    pdf.set_y(top + max(left_height, right_height) + 2)

    if detections:
        _section(pdf, "Deteccion de alteraciones")
        for signal in detections.values():
            if isinstance(signal, dict):
                _detection_row(pdf, signal)

    _section(pdf, "Metadatos y posibles evidencias")
    _metadata_block(pdf, metadata or record.get("metadata") or {})

    _section(pdf, "Observaciones del analista")
    _notes_block(pdf, notes or [])

    if history:
        _section(pdf, "Historial del caso")
        _history_block(pdf, history)

    if related:
        _section(pdf, "Evidencias relacionadas (similitud visual)")
        _related_block(pdf, related)

    pdf.ln(3)
    pdf.set_draw_color(*RULE)
    pdf.line(MARGIN, pdf.get_y(), PAGE_WIDTH - MARGIN, pdf.get_y())
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_text_color(*ACCENT)
    pdf.set_x(MARGIN)
    pdf.multi_cell(
        CONTENT_WIDTH,
        4,
        _text(
            "El sistema no determina fraude: prioriza casos para revision humana. "
            "La decision final corresponde al analista."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_text_color(*MUTED)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    generated = f" Generado por {generated_by}." if generated_by else ""
    pdf.set_x(MARGIN)
    pdf.multi_cell(
        CONTENT_WIDTH,
        3.6,
        _text(
            f"Generado el {stamp}.{generated} Documento construido a partir del registro "
            "auditable del servidor; el score es una probabilidad sobre la imagen completa "
            "y no una certeza."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    return bytes(pdf.output())


def _header(pdf: ReportPDF, record: dict[str, Any], logo_text: str) -> None:
    pdf.set_fill_color(*HEADER)
    pdf.rect(0, 0, PAGE_WIDTH, 30, "F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(MARGIN, 9, 10, 10, "F")
    pdf.set_fill_color(*PAPER)
    pdf.rect(MARGIN + 3.2, 12.2, 3.6, 3.6, "F")
    pdf.set_xy(MARGIN + 14, 9)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(100, 5, _text(logo_text.upper()))
    pdf.set_xy(MARGIN + 14, 15)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(204, 202, 196)
    pdf.cell(100, 4, _text("PLATAFORMA DE ANALISIS DE IMAGENES PARA ANTIFRAUDE"))
    pdf.set_xy(PAGE_WIDTH - MARGIN - 55, 9)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(55, 4, _text("REPORTE CONFIDENCIAL"), align="R")
    pdf.set_xy(PAGE_WIDTH - MARGIN - 55, 14)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(204, 202, 196)
    pdf.cell(
        55,
        4,
        _text(_stamp(record.get("created_at"))),
        align="R",
    )
    pdf.set_y(34)


def _case_strip(pdf: ReportPDF, record: dict[str, Any]) -> None:
    case_id = str(record.get("case_id") or record.get("id") or "-")
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*INK)
    pdf.cell(0, 9, _text("Reporte de caso"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Courier", "B", 11)
    pdf.set_text_color(*ACCENT)
    pdf.cell(0, 6, _text(case_id), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*INK)
    pdf.line(MARGIN, pdf.get_y() + 1, PAGE_WIDTH - MARGIN, pdf.get_y() + 1)
    pdf.ln(4)


def _summary_block(pdf: ReportPDF, record: dict[str, Any]) -> None:
    score = float(record.get("score", 0) or 0)
    risk = str(record.get("risk_level") or record.get("priority") or "low")
    status = str(record.get("status") or "pending")
    top = pdf.get_y()
    box_width = 58

    pdf.set_fill_color(24, 26, 28)
    pdf.rect(MARGIN, top, box_width, 30, "F")
    pdf.set_xy(MARGIN + 4, top + 4)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(204, 202, 196)
    pdf.cell(50, 4, _text("PROBABILIDAD DE SINTESIS"))
    pdf.set_xy(MARGIN + 4, top + 9)
    pdf.set_font("Helvetica", "B", 26)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(50, 13, f"{score:.2f}")
    pdf.set_xy(MARGIN + 38, top + 16)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(204, 202, 196)
    pdf.cell(16, 5, "/ 1.00")

    left = MARGIN + box_width + 6
    row = top
    _summary_item(pdf, left, row, "Resultado", str(record.get("result_label") or "—"))
    _summary_item(
        pdf,
        left + 59,
        row,
        "Riesgo",
        str(record.get("risk_label") or PRIORITY_LABELS.get(risk, risk)),
        color=RISK_COLORS.get(risk, MUTED),
    )
    row += 8
    _summary_item(
        pdf,
        left,
        row,
        "Estado",
        STATUS_LABELS.get(status, status),
    )
    _summary_item(
        pdf,
        left + 59,
        row,
        "Asignado a",
        str(record.get("assigned_to_name") or "Sin asignar"),
    )
    row += 8
    _summary_item(pdf, left, row, "Creado por", str(record.get("created_by_name") or "-"))
    _summary_item(pdf, left + 59, row, "Resolucion", str(record.get("resolution") or "-"))
    pdf.set_y(top + 33)


def _summary_item(
    pdf: ReportPDF,
    x: float,
    y: float,
    label: str,
    value: str,
    *,
    color: tuple[int, int, int] = INK,
) -> None:
    pdf.set_xy(x, y)
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_text_color(*MUTED)
    pdf.cell(57, 3.5, _fit_text(pdf, label.upper(), 56))
    pdf.set_xy(x, y + 3.4)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*color)
    pdf.cell(57, 4.2, _fit_text(pdf, value, 56))


def _score_scale(pdf: ReportPDF, record: dict[str, Any]) -> None:
    score = max(0.0, min(1.0, float(record.get("score", 0) or 0)))
    threshold = max(0.0, min(1.0, float(record.get("threshold", 0.5) or 0.5)))
    top = pdf.get_y()
    width = CONTENT_WIDTH
    pdf.set_fill_color(228, 226, 219)
    pdf.rect(MARGIN, top, width, 4, "F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(MARGIN, top, width * score, 4, "F")
    marker = MARGIN + width * threshold
    pdf.set_draw_color(24, 26, 28)
    pdf.set_line_width(0.7)
    pdf.line(marker, top - 1.5, marker, top + 5.5)
    pdf.set_line_width(0.2)
    label_y = top + 5.5
    pdf.set_font("Helvetica", "", 6.5)
    pdf.set_text_color(*MUTED)
    pdf.set_xy(MARGIN, label_y)
    pdf.cell(20, 3.5, _text("0.00"))
    pdf.set_xy(MARGIN + width - 20, label_y)
    pdf.cell(20, 3.5, _text("1.00"), align="R")
    tau = _text(f"tau {threshold:.2f}")
    tau_width = pdf.get_string_width(tau) + 1.0
    tau_x = min(
        max(marker - tau_width / 2, MARGIN + 20),
        MARGIN + width - 20 - tau_width,
    )
    pdf.set_xy(tau_x, label_y)
    pdf.cell(tau_width, 3.5, tau, align="C")
    pdf.set_y(top + 11)


def _section(pdf: ReportPDF, title: str) -> None:
    if pdf.get_y() > 250:
        pdf.add_page()
    pdf.ln(2.5)
    pdf.set_x(MARGIN)
    pdf.set_font("Helvetica", "B", 8.8)
    pdf.set_text_color(*INK)
    pdf.cell(0, 5, _text(title.upper()), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*RULE)
    pdf.line(MARGIN, pdf.get_y(), PAGE_WIDTH - MARGIN, pdf.get_y())
    pdf.ln(2)


def _paragraph(pdf: ReportPDF, text: str) -> None:
    pdf.set_font("Helvetica", "", 8.6)
    pdf.set_text_color(*INK)
    pdf.set_x(MARGIN)
    pdf.multi_cell(CONTENT_WIDTH, 4.4, _text(text), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _bullets(pdf: ReportPDF, items: list[str]) -> None:
    pdf.set_font("Helvetica", "", 8.2)
    pdf.set_text_color(*INK)
    for item in items:
        pdf.set_x(MARGIN)
        pdf.multi_cell(CONTENT_WIDTH, 4.2, _text(f"-  {item}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _factor(pdf: ReportPDF, label: str, value: str, detail: str) -> None:
    pdf.set_x(MARGIN)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*INK)
    pdf.cell(58, 4.2, _fit_text(pdf, label, 57))
    pdf.set_font("Courier", "", 7.6)
    pdf.set_text_color(*ACCENT)
    pdf.cell(
        CONTENT_WIDTH - 58,
        4.2,
        _fit_text(pdf, value, CONTENT_WIDTH - 59),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    if detail:
        pdf.set_x(MARGIN)
        pdf.set_font("Helvetica", "", 7.2)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(CONTENT_WIDTH, 3.6, _text(detail), new_x="LMARGIN", new_y="NEXT")


def _detection_row(pdf: ReportPDF, signal: dict[str, Any]) -> None:
    status = str(signal.get("status", "inconclusive"))
    color = {
        "detected": (161, 26, 36),
        "suspicious": (182, 90, 18),
        "inconclusive": (154, 123, 16),
        "not_detected": (47, 107, 79),
        "not_available": (120, 120, 120),
        "not_applicable": (120, 120, 120),
    }.get(status, MUTED)
    label = str(signal.get("label", signal.get("key", "-")))
    pdf.set_x(MARGIN)
    pdf.set_font("Helvetica", "B", 8.2)
    pdf.set_text_color(*INK)
    pdf.cell(58, 4.5, _fit_text(pdf, label, 57))
    pdf.set_font("Helvetica", "B", 7.4)
    pdf.set_text_color(*color)
    pdf.cell(26, 4.5, _fit_text(pdf, DETECTION_STATUS_LABELS.get(status, status).upper(), 25))
    pdf.set_font("Helvetica", "", 7.4)
    pdf.set_text_color(*MUTED)
    pdf.cell(
        44,
        4.5,
        _fit_text(pdf, signal.get("source", ""), 43),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    detail = str(signal.get("detail", ""))
    if detail:
        pdf.set_x(MARGIN)
        pdf.set_font("Helvetica", "", 7.4)
        pdf.set_text_color(*INK)
        pdf.multi_cell(CONTENT_WIDTH, 3.7, _text(detail), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.6)


def _metadata_block(pdf: ReportPDF, metadata: dict[str, Any]) -> None:
    if not metadata:
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 5, _text("Metadatos no disponibles."), new_x="LMARGIN", new_y="NEXT")
        return
    _two_column(
        pdf,
        [
            ("Resolucion", f"{metadata.get('width', '-')}x{metadata.get('height', '-')} px"),
            ("Megapixeles", str(metadata.get("megapixels", "-"))),
            ("Tamano", _human_size(metadata.get("size_bytes"))),
            ("Formato", str(metadata.get("format", "-")).upper()),
            ("Modo de color", str(metadata.get("mode", "-"))),
            ("Camara", str(metadata.get("camera_label") or "no declarada")),
            ("Dispositivo", str(metadata.get("camera_model") or "no declarado")),
            (
                "Fecha de creacion",
                _stamp(metadata.get("created_at"))
                if metadata.get("created_at")
                else "no declarada",
            ),
            ("EXIF", "presente" if metadata.get("exif_present") else "ausente"),
            ("GPS", "presente" if metadata.get("gps_present") else "ausente"),
            ("Perfil ICC", "si" if metadata.get("icc_profile") else "no"),
            ("Software", ", ".join(metadata.get("software") or [])[:90] or "no declarado"),
        ],
    )
    flags = metadata.get("flags") or []
    if flags:
        pdf.ln(1)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*INK)
        pdf.cell(0, 4, _text("Posibles evidencias"), new_x="LMARGIN", new_y="NEXT")
        for flag in flags:
            severity = str(flag.get("severity", "info"))
            color = SEVERITY_COLORS.get(severity, MUTED)
            pdf.set_font("Helvetica", "B", 7.8)
            pdf.set_text_color(*color)
            pdf.set_x(MARGIN)
            pdf.multi_cell(
                CONTENT_WIDTH,
                3.8,
                _text(f"[{severity.upper()}] {flag.get('label', '')}: {flag.get('detail', '')}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )
    else:
        _note_box(pdf, "No se encontraron senales relevantes en los metadatos.")


def _notes_block(pdf: ReportPDF, notes: list[dict[str, Any]]) -> None:
    if not notes:
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 5, _text("Sin observaciones registradas."), new_x="LMARGIN", new_y="NEXT")
        return
    for note in notes:
        stamp = _stamp(note.get("created_at"))
        author = str(note.get("author_name") or note.get("author") or "")
        pdf.set_x(MARGIN)
        pdf.set_font("Helvetica", "B", 7.8)
        pdf.set_text_color(*INK)
        pdf.cell(0, 4, _text(f"{stamp}  {author}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 8.2)
        pdf.multi_cell(
            CONTENT_WIDTH,
            4,
            _text(str(note.get("note", ""))),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(1)


def _history_block(pdf: ReportPDF, history: list[dict[str, Any]]) -> None:
    for event in history[:40]:
        stamp = _stamp(event.get("created_at")).replace(" UTC", "")
        label = str(event.get("action_label") or event.get("action") or "")
        actor = str(event.get("actor_name") or event.get("actor") or "")
        description = str(event.get("description") or "")
        pdf.set_x(MARGIN)
        pdf.set_font("Helvetica", "B", 7.4)
        pdf.set_text_color(*ACCENT)
        pdf.cell(33, 3.8, _text(stamp))
        pdf.set_font("Helvetica", "", 7.4)
        pdf.set_text_color(*INK)
        pdf.multi_cell(
            CONTENT_WIDTH - 33,
            3.8,
            _text(f"{label} - {description} ({actor})"),
            new_x="LMARGIN",
            new_y="NEXT",
        )


def _hash_line(pdf: ReportPDF, label: str, value: str) -> None:
    """Hash completo en monoespaciada (no se trunca como en la rejilla)."""
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 3.4, _text(label.upper()), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Courier", "", 7.6)
    pdf.set_text_color(*INK)
    pdf.set_x(MARGIN)
    pdf.multi_cell(CONTENT_WIDTH, 4.0, _text(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _related_block(pdf: ReportPDF, related: list[dict[str, Any]]) -> None:
    for item in related[:8]:
        similarity = float(item.get("similarity") or 0)
        pdf.set_x(MARGIN)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*ACCENT)
        pdf.cell(40, 4.2, _fit_text(pdf, item.get("case_id", "-"), 39))
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*INK)
        pdf.cell(16, 4.2, f"{similarity:.1f}%")
        pdf.set_font("Helvetica", "", 7.6)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(
            CONTENT_WIDTH - 56,
            4.2,
            _text(
                f"{item.get('status_label', '')} - "
                f"{item.get('assigned_to_name') or 'sin asignar'} - "
                f"resultado {item.get('result_label', '')}"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )


def _note_box(pdf: ReportPDF, text: str) -> None:
    top = pdf.get_y()
    pdf.set_fill_color(244, 238, 220)
    pdf.set_font("Helvetica", "", 7.6)
    pdf.set_text_color(*MUTED)
    value = _text(text)
    measured = pdf.multi_cell(
        CONTENT_WIDTH - 5,
        3.6,
        value,
        dry_run=True,
        output="HEIGHT",
    )
    height = max(7.0, float(measured) + 4.0)
    pdf.rect(MARGIN, top, CONTENT_WIDTH, height, "F")
    pdf.set_xy(MARGIN + 2.5, top + 2)
    pdf.multi_cell(
        CONTENT_WIDTH - 5,
        3.6,
        value,
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_y(top + height + 2)


def _two_column(pdf: ReportPDF, rows: list[tuple[str, str]]) -> None:
    column_width = CONTENT_WIDTH / 2 - 2
    for index in range(0, len(rows), 2):
        left = rows[index]
        right = rows[index + 1] if index + 1 < len(rows) else None
        top = pdf.get_y()
        if top + 7.2 > pdf.h - 20:
            pdf.add_page()
            top = pdf.get_y()
        _kv(pdf, MARGIN, top, column_width, left[0], left[1])
        if right:
            _kv(pdf, MARGIN + column_width + 4, top, column_width, right[0], right[1])
        pdf.set_y(top + 7.2)


def _kv(pdf: ReportPDF, x: float, y: float, width: float, label: str, value: str) -> None:
    pdf.set_xy(x, y)
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_text_color(*MUTED)
    pdf.cell(width, 3.4, _fit_text(pdf, label.upper(), width - 1))
    pdf.set_xy(x, y + 3.2)
    pdf.set_font("Helvetica", "B", 8.2)
    pdf.set_text_color(*INK)
    pdf.cell(width, 3.8, _fit_text(pdf, value, width - 1))


def _latency(value: object) -> str:
    try:
        milliseconds = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "-"
    if milliseconds >= 1000:
        return f"{milliseconds / 1000:.2f} s"
    return f"{milliseconds:.0f} ms"


def _decode_data_url(value: str | None) -> bytes | None:
    if not value or "," not in value:
        return None
    header, _, payload = value.partition(",")
    if "base64" not in header:
        return None
    try:
        return base64.b64decode(payload)
    except ValueError:
        return None


def _fit(image_bytes: bytes, max_w: float, max_h: float) -> tuple[float, float] | None:
    """Dimensiones en mm que conservan la proporcion dentro de la caja."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(image_bytes)) as image:
            width, height = image.size
    except Exception:
        return None
    if not width or not height:
        return None
    scale = min(max_w / width, max_h / height)
    return width * scale, height * scale


def _image_block(
    pdf: ReportPDF,
    image_bytes: bytes | None,
    caption: str,
    x: float,
    max_w: float,
    max_h: float,
) -> float:
    """Dibuja una imagen con pie y devuelve la altura ocupada en mm."""
    pdf.set_font("Helvetica", "", 7.2)
    pdf.set_text_color(*MUTED)
    if not image_bytes:
        pdf.set_xy(x, pdf.get_y())
        pdf.cell(max_w, 5, _text(f"{caption}: no disponible"), new_x="LEFT", new_y="NEXT")
        return 8
    fitted = _fit(image_bytes, max_w, max_h)
    if fitted is None:
        return 8
    width, height = fitted
    top = pdf.get_y()
    pdf.image(io.BytesIO(image_bytes), x=x, y=top, w=width)
    pdf.set_xy(x, top + height + 1.5)
    pdf.cell(max_w, 4, _fit_text(pdf, caption, max_w))
    return height + 6
