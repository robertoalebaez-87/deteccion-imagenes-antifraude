"""Interfaz de linea de comandos para el scoring auditable."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from .config import load_config
from .entities import Configuration, Evaluation, EvaluationOutcome
from .errors import ConfigurationError, EvaluationError
from .inference import evaluate_and_audit


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser de argumentos de la CLI."""
    parser = argparse.ArgumentParser(
        prog="deteccion-imagenes-antifraude",
        description="Evalua imagenes Real/Fake con score auditable.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    evaluate_parser = subparsers.add_parser("evaluate", help="Evalua una imagen.")
    evaluate_parser.add_argument("image", type=Path, help="Ruta de la imagen JPEG/PNG/WebP.")
    evaluate_parser.add_argument(
        "--tau",
        "--threshold",
        dest="threshold",
        type=float,
        default=None,
        help="tau (umbral) de decision Real/Fake en [0,1] (default 0.5).",
    )
    evaluate_parser.add_argument("--format", choices=("text", "json"), default="text")
    evaluate_parser.add_argument("--config", type=Path, default=None)
    evaluate_parser.add_argument("--audit-path", type=Path, default=None)
    evaluate_parser.add_argument(
        "--allow-external",
        action="store_true",
        help="Habilita el respaldo externo (opt-in).",
    )
    return parser


def _apply_overrides(config: Configuration, args: argparse.Namespace) -> Configuration:
    overrides: dict[str, Any] = {}
    if args.threshold is not None:
        overrides["threshold"] = args.threshold
    if args.audit_path is not None:
        overrides["audit_path"] = str(args.audit_path)
    if args.allow_external:
        overrides["external_fallback"] = True
    if not overrides:
        return config
    try:
        return replace(config, **overrides)
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc


def _resolve_image(image: Path, config: Configuration) -> Path:
    if config.image_dir and not image.is_absolute():
        return Path(config.image_dir) / image
    return image


def _source_label(evaluation: Evaluation) -> str:
    model = evaluation.model_version.split("@", 1)[0]
    if evaluation.source == "local":
        return f"modelo local ({model})"
    return f"Space MaaS ({model})"


def _render_text(outcome: EvaluationOutcome) -> str:
    evaluation = outcome.evaluation
    fake_pct = evaluation.score * 100
    real_pct = (1.0 - evaluation.score) * 100
    confidence = max(fake_pct, real_pct)
    return "\n".join(
        [
            f"## Verdict: {evaluation.label.title()}",
            f"**Confidence:** {confidence:.1f}%",
            "",
            "---",
            f"Real: {real_pct:.1f}%",
            f"Fake: {fake_pct:.1f}%",
            f"Fuente: {_source_label(evaluation)}",
        ]
    )


def _report_error(message: str, code: int, output_format: str) -> None:
    if output_format == "json":
        payload = json.dumps({"error": message, "code": code}, ensure_ascii=False)
        print(payload, file=sys.stderr)
    else:
        print(f"Error: {message}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada de la CLI. Devuelve el codigo de salida."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "evaluate":
        parser.error(f"comando no soportado: {args.command}")
    try:
        config = _apply_overrides(load_config(args.config), args)
        outcome = evaluate_and_audit(_resolve_image(args.image, config), config)
    except EvaluationError as exc:
        _report_error(str(exc), exc.exit_code, args.format)
        return exc.exit_code
    if args.format == "json":
        print(json.dumps(outcome.evaluation.as_record(), ensure_ascii=False))
    else:
        print(_render_text(outcome))
    return 0
