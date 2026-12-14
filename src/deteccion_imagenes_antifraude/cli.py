"""Interfaz de linea de comandos para el scoring auditable."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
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
    purge_parser = subparsers.add_parser(
        "purge",
        help="Purga evidencias vencidas por retencion (simula por defecto).",
    )
    purge_parser.add_argument(
        "--apply",
        action="store_true",
        help="Elimina de verdad; sin esta opcion solo lista candidatos.",
    )
    purge_parser.add_argument("--limit", type=int, default=100)
    purge_parser.add_argument(
        "--now",
        default=None,
        help="Fecha ISO para simular el paso del tiempo (pruebas).",
    )
    purge_parser.add_argument("--format", choices=("text", "json"), default="text")
    verify_parser = subparsers.add_parser(
        "verify-audit",
        help="Verifica la cadena de hashes del historial auditable.",
    )
    verify_parser.add_argument("--format", choices=("text", "json"), default="text")
    webhook_parser = subparsers.add_parser(
        "deliver-webhooks",
        help="Encola eventos nuevos y entrega los webhooks pendientes.",
    )
    webhook_parser.add_argument("--limit", type=int, default=100)
    webhook_parser.add_argument("--format", choices=("text", "json"), default="text")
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


def _parse_now(value: str | None) -> datetime | None:
    """Convierte ``--now`` en datetime UTC (o None)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ConfigurationError(f"--now no es una fecha ISO valida: {value}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _run_purge(args: argparse.Namespace) -> int:
    """Ejecuta la purga simulada o real sobre el contenedor local."""
    from .container import Container
    from .services.retention_service import RetentionService

    try:
        now = _parse_now(args.now)
    except ConfigurationError as exc:
        _report_error(str(exc), 2, args.format)
        return 2
    container = Container.build()
    container.database.migrate()
    result = RetentionService(
        container.cases_repository,
        container.storage,
        container.audit,
    ).purge(now=now, apply=bool(args.apply), limit=max(1, int(args.limit)))
    if args.format == "json":
        print(
            json.dumps(
                {
                    "applied": result.applied,
                    "purged": result.purged,
                    "candidates": [
                        {
                            "case_id": item.case_id,
                            "created_at": item.created_at.isoformat(),
                            "retention_days": item.retention_days,
                            "expires_at": item.expires_at.isoformat(),
                        }
                        for item in result.candidates
                    ],
                },
                ensure_ascii=False,
            )
        )
    else:
        mode = "aplicado" if result.applied else "simulacion"
        print(
            f"Purga ({mode}): {len(result.candidates)} evidencias vencidas, "
            f"{result.purged} eliminadas."
        )
        for item in result.candidates:
            print(
                f"- {item.case_id} · retenidos {item.retention_days} dias · "
                f"vencio {item.expires_at:%Y-%m-%d}"
            )
    return 0


def _run_verify_audit(args: argparse.Namespace) -> int:
    """Comprueba la cadena de hashes del historial auditable."""
    from .container import Container

    container = Container.build()
    container.database.migrate()
    valid, first_invalid = container.audit.verify()
    if args.format == "json":
        print(
            json.dumps(
                {"valid": valid, "first_invalid_id": first_invalid},
                ensure_ascii=False,
            )
        )
    elif valid:
        print("Cadena de auditoria valida.")
    else:
        print(f"Cadena de auditoria alterada en el evento {first_invalid}.")
    return 0 if valid else 1


def _run_deliver_webhooks(args: argparse.Namespace) -> int:
    """Ejecuta una pasada del worker de webhooks."""
    from .container import Container

    container = Container.build()
    container.database.migrate()
    result = container.webhooks.run_once(limit=max(1, int(args.limit)))
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(
            "Webhooks: "
            f"{result['enqueued']} encolados, {result['delivered']} entregados, "
            f"{result['retried']} reintentos, {result['failed']} fallidos."
        )
    return 0 if result["failed"] == 0 else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada de la CLI. Devuelve el codigo de salida."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "purge":
        return _run_purge(args)
    if args.command == "verify-audit":
        return _run_verify_audit(args)
    if args.command == "deliver-webhooks":
        return _run_deliver_webhooks(args)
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
