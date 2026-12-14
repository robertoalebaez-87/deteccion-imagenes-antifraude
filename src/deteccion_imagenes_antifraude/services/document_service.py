"""Consistencia interna de documentos a partir del texto reconocido.

Las reglas buscan contradicciones que un documento legítimo no deberia tener:
totales distintos, campos repetidos con valores diferentes, fechas futuras o
montos ilegibles. Ninguna regla emite un veredicto: produce indicios para la
revision humana y nunca devuelve el texto completo (puede contener datos
personales).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

_MONEY_WORDS = (
    "total",
    "subtotal",
    "iva",
    "impuesto",
    "valor",
    "monto",
    "precio",
    "pago",
    "saldo",
    "descuento",
    "base",
    "neto",
    "bruto",
)
_CURRENCY_WORDS = ("usd", "cop", "eur", "mxn", "ars", "clp", "pen", "soles", "pesos")
_NUMBER_RE = re.compile(r"\d[\d.,]*\d|\d")
_FIELD_RE = re.compile(r"^([A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]{3,24}):\s*(.+)$")
_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_WORD_DATE_RE = re.compile(r"\b(\d{1,2})\s+de\s+([a-z]+)\s+de\s+(\d{4})\b")


def normalize(text: str) -> str:
    """Minusculas sin acentos, para comparar etiquetas."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def parse_amount(token: str) -> float | None:
    """Interpreta montos con separadores de miles y decimales de ambos estilos."""
    clean = re.sub(r"[^\d.,]", "", token)
    if not clean:
        return None
    if "," in clean and "." in clean:
        if clean.rfind(",") > clean.rfind("."):
            clean = clean.replace(".", "").replace(",", ".")
        else:
            clean = clean.replace(",", "")
    elif "," in clean:
        head, _, tail = clean.rpartition(",")
        if head and 1 <= len(tail) <= 2:
            clean = f"{head.replace(',', '')}.{tail}"
        else:
            clean = clean.replace(",", "")
    elif clean.count(".") >= 2:
        clean = clean.replace(".", "")
    else:
        head, _, tail = clean.rpartition(".")
        if head and len(tail) == 3:
            clean = clean.replace(".", "")
    try:
        return float(clean)
    except ValueError:
        return None


def check_document(text: str, confidences: Sequence[float] = ()) -> dict[str, Any]:
    """Resume el documento y devuelve sus contradicciones internas."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    findings: list[dict[str, Any]] = []

    totals = _totals(lines)
    distinct_totals = sorted(set(totals))
    if len(distinct_totals) > 1:
        shown = ", ".join(_money(value) for value in distinct_totals[:5])
        findings.append(
            _finding(
                "totals_conflict",
                "Totales contradictorios",
                f"El documento muestra totales distintos: {shown}.",
                0.5,
            )
        )
    elif not totals and any(_amounts(line) for line in lines):
        findings.append(
            _finding(
                "missing_total",
                "Sin total legible",
                "Hay montos pero no una línea de total reconocible.",
                0.15,
            )
        )

    today = datetime.now(UTC).date()
    dates = _dates(lines)
    future = sorted(value for value in dates if value > today.isoformat())
    if future:
        findings.append(
            _finding(
                "future_date",
                "Fecha futura",
                f"El documento declara fechas posteriores a hoy: {', '.join(future[:5])}.",
                0.4,
            )
        )

    duplicates = _duplicate_fields(lines)
    if duplicates:
        labels = ", ".join(sorted(duplicates)[:5])
        findings.append(
            _finding(
                "duplicate_fields",
                "Campos repetidos con valores distintos",
                f"Etiquetas con más de un valor: {labels}.",
                0.25,
            )
        )

    illegible = [
        line
        for line in lines
        if "\ufffd" in line and (any(word in normalize(line) for word in _MONEY_WORDS))
    ]
    if illegible:
        findings.append(
            _finding(
                "illegible_total",
                "Monto ilegible",
                "El OCR no pudo leer caracteres en una línea de dinero.",
                0.15,
            )
        )

    confidence = round(sum(confidences) / len(confidences), 4) if len(confidences) else 1.0
    return {
        "text_chars": len(text),
        "lines": len(lines),
        "confidence": confidence,
        "totals": distinct_totals,
        "dates": sorted(set(dates)),
        "findings": findings,
        "risk": round(min(1.0, sum(float(item["weight"]) for item in findings)), 4),
    }


def _amounts(line: str) -> list[float]:
    """Montos plausibles de una línea (evita confundir NIT o códigos con dinero)."""
    normalized = normalize(line)
    has_money = (
        "$" in line
        or any(word in normalized for word in _MONEY_WORDS)
        or any(word in normalized for word in _CURRENCY_WORDS)
    )
    values: list[float] = []
    for match in _NUMBER_RE.finditer(line):
        token = match.group()
        tail = re.split(r"[.,]", token)[-1]
        looks_decimal = bool(re.search(r"[.,]", token)) and len(tail) in {1, 2}
        if not has_money and not looks_decimal:
            continue
        value = parse_amount(token)
        if value is not None:
            values.append(value)
    return values


def _totals(lines: list[str]) -> list[float]:
    totals: list[float] = []
    for index, line in enumerate(lines):
        normalized = normalize(line)
        if "subtotal" in normalized or not re.search(r"\btotal\b", normalized):
            continue
        values = _amounts(line)
        if not values and index + 1 < len(lines):
            values = _amounts(lines[index + 1])
        totals.extend(values)
    return totals


def _dates(lines: list[str]) -> list[str]:
    dates: list[str] = []
    for line in lines:
        normalized = normalize(line)
        for match in _ISO_DATE_RE.finditer(normalized):
            dates.append(f"{match.group(1)}-{match.group(2)}-{match.group(3)}")
        for match in _NUMERIC_DATE_RE.finditer(normalized):
            day, month, year = match.groups()
            year = year if len(year) == 4 else f"20{year}"
            dates.append(_iso(day, month, year))
        for match in _WORD_DATE_RE.finditer(normalized):
            day, month_name, year = match.groups()
            month = _MONTHS.get(month_name)
            if month:
                dates.append(_iso(day, str(month), year))
    return [value for value in dates if value]


def _iso(day: str, month: str, year: str) -> str:
    try:
        return datetime(int(year), int(month), int(day)).date().isoformat()
    except ValueError:
        return ""


def _duplicate_fields(lines: list[str]) -> dict[str, list[str]]:
    grouped: dict[str, set[str]] = {}
    for line in lines:
        match = _FIELD_RE.match(line)
        if not match:
            continue
        label = normalize(match.group(1)).strip()
        value = normalize(match.group(2)).strip()
        if label and value:
            grouped.setdefault(label, set()).add(value)
    return {label: sorted(values) for label, values in grouped.items() if len(values) > 1}


def _money(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ")


def _finding(code: str, label: str, detail: str, weight: float) -> dict[str, Any]:
    return {"code": code, "label": label, "detail": detail, "weight": weight}
