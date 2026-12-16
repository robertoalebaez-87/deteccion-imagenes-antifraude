"""Calibracion de umbral y evaluacion congelada del split test (US-06, H3/H4).

Flujo:
1. Lee `data/splits_manifest.json` (por imagen: path, class 0/1, split, sha256).
2. Obtiene el score de fake-probabilidad a traves de un proveedor inyectable
   (o de un archivo de scores con `--scores`). No depende de Hugging Face.
3. Calibra el umbral optimo `t` EXCLUSIVAMENTE sobre el split "val", buscando
   Recall Fake >= target_recall y FPR Real <= max_fpr.
4. Guarda `config/threshold.yaml` con el umbral calibrado.
5. Evalua UNA SOLA VEZ el split "test" y escribe `reports/test_frozen.json`.

Convenciones:
- `class`: 0 = Real, 1 = Fake.
- `score`: probabilidad de Fake en [0, 1]; se predice "fake" si score >= umbral.
- Recall Fake = TP / (TP + FN); FPR Real = FP / (FP + TN).
- El umbral "optimo" es el que maximiza Recall Fake entre los que cumplen ambas
  restricciones (mas sensible); ante empate, menor FPR y luego menor umbral.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_MANIFEST = Path("data/splits_manifest.json")
DEFAULT_CONFIG = Path("config/threshold.yaml")
DEFAULT_REPORT = Path("reports/test_frozen.json")

DEFAULT_THRESHOLD = 0.5
DEFAULT_TARGET_RECALL = 0.70
DEFAULT_MAX_FPR = 0.05
DEFAULT_CALIBRATED_ON = "val"

ScoreProvider = Callable[[Mapping[str, object]], float]


@dataclass(frozen=True, slots=True)
class SplitMetrics:
    """Metricas de un split a un umbral fijo."""

    total: int
    positives: int
    negatives: int
    true_positives: int
    false_negatives: int
    false_positives: int
    true_negatives: int
    recall: float
    fpr: float
    accuracy: float


@dataclass(frozen=True, slots=True)
class CalibrationResult:
    """Umbral calibrado y si cumplio las restricciones."""

    threshold: float
    feasible: bool
    recall: float
    fpr: float


def _configure_stdout() -> None:
    """Fuerza UTF-8 en la salida para que los acentos se vean bien."""
    with contextlib.suppress(AttributeError, OSError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def load_manifest(path: Path) -> list[dict[str, object]]:
    """Lee la lista `samples` de data/splits_manifest.json."""
    data = json.loads(path.read_text(encoding="utf-8"))
    samples = data.get("samples")
    if not isinstance(samples, list):
        raise ValueError("el manifiesto no contiene la lista 'samples'")
    return [dict(sample) for sample in samples]


def samples_by_split(
    samples: Sequence[Mapping[str, object]], split: str
) -> list[dict[str, object]]:
    """Filtra las muestras de un split ("val" o "test")."""
    return [dict(sample) for sample in samples if sample.get("split") == split]


def load_threshold_config(path: Path) -> dict[str, object]:
    """Lee config/threshold.yaml; devuelve {} si no existe o esta vacio."""
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return dict(data) if isinstance(data, dict) else {}


def compute_metrics_at(pairs: Sequence[tuple[int, float]], threshold: float) -> SplitMetrics:
    """Calcula recall, FPR y matriz de confusion para pares (clase, score)."""
    true_positives = false_negatives = 0
    false_positives = true_negatives = 0
    for class_id, score in pairs:
        predicted_fake = float(score) >= threshold
        if class_id == 1:
            if predicted_fake:
                true_positives += 1
            else:
                false_negatives += 1
        elif predicted_fake:
            false_positives += 1
        else:
            true_negatives += 1
    positives = true_positives + false_negatives
    negatives = false_positives + true_negatives
    total = positives + negatives
    recall = true_positives / positives if positives else 0.0
    fpr = false_positives / negatives if negatives else 0.0
    accuracy = (true_positives + true_negatives) / total if total else 0.0
    return SplitMetrics(
        total,
        positives,
        negatives,
        true_positives,
        false_negatives,
        false_positives,
        true_negatives,
        recall,
        fpr,
        accuracy,
    )


def calibrate_threshold(
    pairs: Sequence[tuple[int, float]],
    target_recall: float,
    max_fpr: float,
    default: float = DEFAULT_THRESHOLD,
) -> CalibrationResult:
    """Busca el umbral factible (Recall >= target y FPR <= max) sobre `pairs`."""
    if not pairs:
        return CalibrationResult(default, False, 0.0, 0.0)
    feasible: list[tuple[float, SplitMetrics]] = []
    for candidate in sorted({float(score) for _, score in pairs}):
        metrics = compute_metrics_at(pairs, candidate)
        if metrics.recall >= target_recall and metrics.fpr <= max_fpr:
            feasible.append((candidate, metrics))
    if feasible:
        threshold, metrics = max(
            feasible, key=lambda item: (item[1].recall, -item[1].fpr, -item[0])
        )
        return CalibrationResult(threshold, True, metrics.recall, metrics.fpr)
    metrics = compute_metrics_at(pairs, default)
    return CalibrationResult(default, False, metrics.recall, metrics.fpr)


def _load_scores(path: Path) -> dict[str, float]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(key): float(value) for key, value in data.items()}


def _file_provider(scores: Mapping[str, float]) -> ScoreProvider:
    def provider(sample: Mapping[str, object]) -> float:
        key = str(sample.get("sha256", ""))
        if key not in scores:
            raise KeyError(f"no hay score para sha256 {key}")
        return float(scores[key])

    return provider


def _rejecting_provider(_sample: Mapping[str, object]) -> float:
    raise RuntimeError("sin fuente de scores: usa --scores <json> o inyecta un proveedor")


def _resolve_provider(
    score_provider: ScoreProvider | None, scores_path: Path | None
) -> ScoreProvider:
    if score_provider is not None:
        return score_provider
    if scores_path is not None:
        return _file_provider(_load_scores(scores_path))
    return _rejecting_provider


def build_config_payload(
    threshold: float, calibrated_on: str, target_recall: float, max_fpr: float
) -> dict[str, object]:
    """Construye el contenido de config/threshold.yaml."""
    return {
        "threshold": round(float(threshold), 6),
        "calibrated_on": calibrated_on,
        "target_recall": round(float(target_recall), 6),
        "max_fpr": round(float(max_fpr), 6),
    }


def build_report(
    calibration: CalibrationResult,
    metrics: SplitMetrics,
    *,
    calibrated_on: str,
    target_recall: float,
    max_fpr: float,
) -> dict[str, object]:
    """Construye el contenido de reports/test_frozen.json."""
    return {
        "threshold": round(float(calibration.threshold), 6),
        "calibrated_on": calibrated_on,
        "target_recall": round(float(target_recall), 6),
        "max_fpr": round(float(max_fpr), 6),
        "feasible": calibration.feasible,
        "test": {
            "total": metrics.total,
            "recall_fake": round(metrics.recall, 6),
            "fpr_real": round(metrics.fpr, 6),
            "accuracy": round(metrics.accuracy, 6),
            "confusion_matrix": {
                "true_positive": metrics.true_positives,
                "false_negative": metrics.false_negatives,
                "false_positive": metrics.false_positives,
                "true_negative": metrics.true_negatives,
            },
        },
    }


def roc_auc(pairs: Sequence[tuple[int, float]]) -> float | None:
    """Área bajo la curva ROC por rangos (empates cuentan como medio acierto).

    Devuelve None si no hay ambas clases: el AUC no está definido.
    """
    positives = [score for label, score in pairs if label == 1]
    negatives = [score for label, score in pairs if label != 1]
    if not positives or not negatives:
        return None
    ordered = sorted((score, label) for label, score in pairs)
    ranks: dict[float, float] = {}
    index = 0
    while index < len(ordered):
        end = index
        while end + 1 < len(ordered) and ordered[end + 1][0] == ordered[index][0]:
            end += 1
        average = (index + end) / 2 + 1  # rango medio 1-based
        ranks[ordered[index][0]] = average
        index = end + 1
    rank_sum = sum(ranks[score] for score in positives)
    value = (rank_sum - len(positives) * (len(positives) + 1) / 2) / (
        len(positives) * len(negatives)
    )
    return round(value, 6)


def average_precision(pairs: Sequence[tuple[int, float]]) -> float | None:
    """Precisión media (área bajo la curva precisión-exhaustividad)."""
    positives = sum(1 for label, _ in pairs if label == 1)
    if not positives:
        return None
    ordered = sorted(pairs, key=lambda item: item[1], reverse=True)
    true_positives = false_positives = 0
    total = 0.0
    previous_recall = 0.0
    for label, _ in ordered:
        if label == 1:
            true_positives += 1
        else:
            false_positives += 1
        if label != 1:
            continue
        recall = true_positives / positives
        precision = true_positives / (true_positives + false_positives)
        total += precision * (recall - previous_recall)
        previous_recall = recall
    return round(total, 6)


def bootstrap_interval(
    pairs: Sequence[tuple[int, float]],
    metric: Callable[[Sequence[tuple[int, float]]], float | None],
    *,
    iterations: int = 1000,
    seed: int = 20261214,
) -> list[float] | None:
    """Intervalo percentil 95 % por remuestreo con reemplazo y semilla fija."""
    if not pairs or iterations <= 0:
        return None
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(iterations):
        sample = [pairs[rng.randrange(len(pairs))] for _ in range(len(pairs))]
        value = metric(sample)
        if value is not None:
            values.append(float(value))
    if not values:
        return None
    values.sort()
    low = values[int(0.025 * (len(values) - 1))]
    high = values[int(0.975 * (len(values) - 1))]
    return [round(low, 6), round(high, 6)]


def enrich_report(
    report: dict[str, object],
    pairs: Sequence[tuple[int, float]],
    *,
    threshold: float,
    iterations: int = 1000,
    minimum_sample: int = 30,
) -> dict[str, object]:
    """Añade AUC, PR-AUC, intervalos bootstrap y aviso de muestra al reporte."""

    def at_threshold(sample: Sequence[tuple[int, float]]) -> SplitMetrics:
        return compute_metrics_at(sample, threshold)

    test = report.get("test")
    if not isinstance(test, dict):
        return report
    total = int(test.get("total") or 0)

    def recall(sample: Sequence[tuple[int, float]]) -> float | None:
        return at_threshold(sample).recall

    def fpr(sample: Sequence[tuple[int, float]]) -> float | None:
        return at_threshold(sample).fpr

    def accuracy(sample: Sequence[tuple[int, float]]) -> float | None:
        return at_threshold(sample).accuracy

    test["positives"] = sum(1 for label, _ in pairs if label == 1)
    test["negatives"] = sum(1 for label, _ in pairs if label != 1)
    test["roc_auc"] = roc_auc(pairs)
    test["pr_auc"] = average_precision(pairs)
    test["minimum_sample"] = minimum_sample
    test["conclusive"] = total >= minimum_sample
    test["ci95"] = {
        "recall_fake": bootstrap_interval(pairs, recall, iterations=iterations),
        "fpr_real": bootstrap_interval(pairs, fpr, iterations=iterations),
        "accuracy": bootstrap_interval(pairs, accuracy, iterations=iterations),
        "roc_auc": bootstrap_interval(pairs, roc_auc, iterations=iterations),
    }
    return report


def evaluate(
    manifest_path: Path,
    config_path: Path,
    report_path: Path,
    *,
    score_provider: ScoreProvider | None = None,
    scores_path: Path | None = None,
    target_recall: float | None = None,
    max_fpr: float | None = None,
    bootstrap_iterations: int = 1000,
) -> dict[str, object]:
    """Calibra sobre "val" y evalua "test" una unica vez. Devuelve el reporte."""
    config = load_threshold_config(config_path)
    calibrated_on = str(config.get("calibrated_on", DEFAULT_CALIBRATED_ON))
    if target_recall is None:
        target_recall = float(config.get("target_recall", DEFAULT_TARGET_RECALL))
    if max_fpr is None:
        max_fpr = float(config.get("max_fpr", DEFAULT_MAX_FPR))

    provider = _resolve_provider(score_provider, scores_path)

    samples = load_manifest(manifest_path)
    val = samples_by_split(samples, "val")
    test = samples_by_split(samples, "test")
    if not val:
        raise ValueError("el manifiesto no tiene muestras en el split 'val'")
    if not test:
        raise ValueError("el manifiesto no tiene muestras en el split 'test'")

    val_pairs = [(int(sample["class"]), provider(sample)) for sample in val]
    calibration = calibrate_threshold(val_pairs, target_recall, max_fpr)

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        yaml.safe_dump(
            build_config_payload(calibration.threshold, calibrated_on, target_recall, max_fpr),
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    test_pairs = [(int(sample["class"]), provider(sample)) for sample in test]
    metrics = compute_metrics_at(test_pairs, calibration.threshold)

    report = build_report(
        calibration,
        metrics,
        calibrated_on=calibrated_on,
        target_recall=target_recall,
        max_fpr=max_fpr,
    )
    enrich_report(
        report,
        test_pairs,
        threshold=calibration.threshold,
        iterations=bootstrap_iterations,
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser de argumentos."""
    parser = argparse.ArgumentParser(
        prog="evaluate",
        description="Calibra el umbral sobre 'val' y evalua 'test' (US-06).",
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--scores", type=Path, default=None, help="JSON sha256 -> score")
    parser.add_argument("--target-recall", type=float, default=None)
    parser.add_argument("--max-fpr", type=float, default=None)
    parser.add_argument(
        "--bootstrap-iterations",
        type=int,
        default=1000,
        help="Remuestreos para los intervalos de confianza (0 los omite)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada; devuelve el codigo de salida."""
    _configure_stdout()
    args = build_parser().parse_args(argv)
    try:
        report = evaluate(
            args.manifest,
            args.config,
            args.report,
            scores_path=args.scores,
            target_recall=args.target_recall,
            max_fpr=args.max_fpr,
            bootstrap_iterations=args.bootstrap_iterations,
        )
    except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
