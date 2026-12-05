"""Resumen del registro auditable de evaluaciones (JSONL).

Lee una o varias lineas `Evaluation` y muestra distribucion de score,
etiquetas, recomendaciones, alertas y sensibilidad al umbral. Con
`--report` escribe un informe en Markdown listo para docs/reportes/.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REQUIRED_KEYS = (
    "image_hash",
    "label",
    "score",
    "model_version",
    "threshold",
    "source",
    "low_confidence",
    "recommendation",
    "created_at",
    "retention_days",
)
SWEEP = (0.3, 0.5, 0.7)
DEFAULT_LOG = Path(".deteccion/audit.jsonl")


def _configure_stdout() -> None:
    """Fuerza UTF-8 en la salida para que los acentos se vean bien."""
    with contextlib.suppress(AttributeError, OSError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def load_records(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Lee el JSONL y devuelve (registros validos, lineas invalidas)."""
    records: list[dict[str, Any]] = []
    invalid = 0
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                invalid += 1
                continue
            if not isinstance(item, dict) or any(key not in item for key in REQUIRED_KEYS):
                invalid += 1
                continue
            if not isinstance(item["score"], (int, float)):
                invalid += 1
                continue
            records.append(item)
    return records, invalid


def _pct(count: int, total: int) -> str:
    return f"{count / total * 100:.0f}%" if total else "0%"


def _labels_at(records: list[dict[str, Any]], tau: float) -> Counter[str]:
    return Counter("fake" if float(r["score"]) >= tau else "real" for r in records)


def summarize(records: list[dict[str, Any]], invalid: int) -> dict[str, Any]:
    """Calcula el resumen estadistico del conjunto de registros."""
    scores = [float(r["score"]) for r in records]
    hashes = Counter(str(r["image_hash"]) for r in records)
    thresholds = Counter(round(float(r["threshold"]), 4) for r in records)
    taus = sorted(set(SWEEP) | set(thresholds))
    dates = sorted(str(r["created_at"]) for r in records)
    return {
        "total": len(records),
        "unique": len(hashes),
        "duplicates": sum(count - 1 for count in hashes.values() if count > 1),
        "invalid": invalid,
        "labels": Counter(str(r["label"]) for r in records),
        "recommendations": Counter(str(r["recommendation"]) for r in records),
        "low_confidence": sum(1 for r in records if r["low_confidence"]),
        "external": sum(1 for r in records if r["source"] == "external"),
        "models": Counter(str(r["model_version"]) for r in records),
        "thresholds": thresholds,
        "mean": statistics.fmean(scores) if scores else None,
        "median": statistics.median(scores) if scores else None,
        "min": min(scores) if scores else None,
        "max": max(scores) if scores else None,
        "first": dates[0] if dates else "-",
        "last": dates[-1] if dates else "-",
        "sensitivity": [(tau, _labels_at(records, tau)) for tau in taus],
    }


def render_text(summary: dict[str, Any], source: Path) -> str:
    """Presenta el resumen en texto plano para la terminal."""
    total = summary["total"]
    lines = [
        f"Registro      : {source}",
        f"Registros     : {total} (imagenes unicas: {summary['unique']}, "
        f"duplicados: {summary['duplicates']}, lineas invalidas: {summary['invalid']})",
        f"Fechas        : {summary['first']} -> {summary['last']}",
        f"Modelo(s)     : {', '.join(summary['models']) or '-'}",
        "",
    ]
    if summary["mean"] is None:
        lines.append("Sin registros validos.")
        return "\n".join(lines)
    lines += [
        f"Score de fake : media {summary['mean']:.3f} | mediana {summary['median']:.3f} | "
        f"min {summary['min']:.3f} | max {summary['max']:.3f}",
        "Etiquetas     : "
        + " | ".join(f"{k} {v} ({_pct(v, total)})" for k, v in summary["labels"].items()),
        "Recomendacion : " + " | ".join(f"{k} {v}" for k, v in summary["recommendations"].items()),
        f"Baja confianza: {summary['low_confidence']} | Fuente externa: {summary['external']}",
        "",
        "Umbrales usados: "
        + ", ".join(f"{tau} ({count})" for tau, count in sorted(summary["thresholds"].items())),
        "Sensibilidad (etiqueta segun tau):",
    ]
    for tau, labels in summary["sensitivity"]:
        lines.append(f"  tau={tau:.2f}  fake {labels['fake']}  real {labels['real']}")
    return "\n".join(lines)


def render_markdown(summary: dict[str, Any], source: Path) -> str:
    """Genera el informe en Markdown con la plantilla de la skill."""
    total = summary["total"]
    rows = [
        "# Resumen de resultados",
        "",
        f"**Fuente:** `{source}` ({total} registros, {summary['unique']} imagenes unicas)",
        f"**Modelo(s):** {', '.join(summary['models']) or '-'}",
        f"**Rango:** {summary['first']} -> {summary['last']}",
        "",
        "## Distribucion de score",
        "",
        "| Metrica | Valor |",
        "|---|---|",
        f"| Media | {_fmt(summary['mean'])} |",
        f"| Mediana | {_fmt(summary['median'])} |",
        f"| Min / Max | {_fmt(summary['min'])} / {_fmt(summary['max'])} |",
        "",
        "## Etiquetas y recomendaciones",
        "",
        f"- fake: {summary['labels']['fake']} ({_pct(summary['labels']['fake'], total)})"
        f" - real: {summary['labels']['real']} ({_pct(summary['labels']['real'], total)})",
        f"- Revision prioritaria: {summary['recommendations']['review_priority']}"
        f" - Flujo estandar: {summary['recommendations']['standard_flow']}",
        "",
        "## Alertas",
        "",
        f"- Baja confianza: {summary['low_confidence']} casos"
        f" ({_pct(summary['low_confidence'], total)}) -> revisar manualmente.",
        f"- Fuente externa: {summary['external']} casos (la imagen salio del perimetro).",
        f"- Duplicados: {summary['duplicates']} registros de imagenes ya contadas.",
        f"- Lineas invalidas ignoradas: {summary['invalid']}.",
        "",
        "## Sensibilidad al umbral",
        "",
        "| tau | fake | real |",
        "|---|---|---|",
    ]
    for tau, labels in summary["sensitivity"]:
        rows.append(f"| {tau:.2f} | {labels['fake']} | {labels['real']} |")
    rows += [
        "",
        "## Lectura",
        "",
        "- Sin etiquetas reales no se puede calcular exactitud, precision ni ROC;",
        "  esto describe solo la distribucion y el efecto de tau.",
        "- Pendiente: calibrar tau con el conjunto de referencia y revisar a mano",
        "  los casos de baja confianza.",
        "",
    ]
    return "\n".join(rows)


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser de argumentos."""
    parser = argparse.ArgumentParser(
        prog="analyze_audit",
        description="Resume el registro auditable y opcionalmente escribe un informe Markdown.",
    )
    parser.add_argument("log", nargs="?", type=Path, default=DEFAULT_LOG, help="JSONL de entrada")
    parser.add_argument("--report", type=Path, default=None, help="Ruta del informe Markdown")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada; devuelve el codigo de salida."""
    _configure_stdout()
    args = build_parser().parse_args(argv)
    if not args.log.is_file():
        print(f"ERROR: no existe el registro: {args.log}", file=sys.stderr)
        return 2
    records, invalid = load_records(args.log)
    summary = summarize(records, invalid)
    print(render_text(summary, args.log))
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(render_markdown(summary, args.log) + "\n", encoding="utf-8")
        print(f"\nInforme escrito en: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
