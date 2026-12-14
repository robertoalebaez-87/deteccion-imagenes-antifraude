"""Identidad de caso, priorizacion y lectura del registro auditable.

Todo se deriva del registro JSONL: no hay base de datos ni estado adicional
salvo el sidecar de observaciones del analista.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PRIORITY_ORDER = ("critical", "high", "medium", "low")
CRITICAL_SCORE = 0.85
NEAR_THRESHOLD = 0.15
MAX_NOTE_LENGTH = 1000


def case_id(record: dict[str, Any], audit_line: int | None = None) -> str:
    """ID determinista y unico por linea de registro: C-AAAAMMDD-HASH6-NNNN."""
    line = audit_line if audit_line is not None else record.get("audit_line")
    created = str(record.get("created_at", ""))[:10].replace("-", "")
    digest = str(record.get("image_hash", ""))[:6].upper()
    suffix = f"-{int(line):04d}" if line is not None else ""
    return f"C-{created}-{digest}{suffix}"


def priority_for(score: float, threshold: float, low_confidence: bool = False) -> str:
    """Prioridad de revision derivada del score y tau (no es un nivel de fraude).

    - critical: score >= tau y >= 0.85
    - high:     score >= tau
    - medium:   cerca de tau (<= 0.15 por debajo) o el modelo dudo
    - low:      resto
    """
    if score >= threshold and score >= CRITICAL_SCORE:
        return "critical"
    if score >= threshold:
        return "high"
    if low_confidence or score >= max(0.0, threshold - NEAR_THRESHOLD):
        return "medium"
    return "low"


PRIORITY_LABELS = {
    "critical": "Crítico",
    "high": "Alto",
    "medium": "Medio",
    "low": "Bajo",
}
_PRIORITY_RULES = {
    "critical": "score >= tau y score >= 0.85",
    "high": "score >= tau",
    "medium": "cerca de tau (<= 0.15 por debajo) o baja confianza",
    "low": "resto",
}
_PRIORITY_NEXT_STEPS = {
    "critical": "Revisar de inmediato: el score es alto y supera el umbral.",
    "high": "Revisar antes que el resto: el score supera el umbral.",
    "medium": "Revisar con atención: el caso está cerca del umbral o el modelo dudó.",
    "low": "Puede seguir el flujo estándar: el score está lejos del umbral.",
}


def explain_priority(
    score: float, threshold: float, low_confidence: bool = False
) -> dict[str, Any]:
    """Desglose determinista del nivel de prioridad y de la regla que lo disparó.

    Prioriza la revisión, no dictamina fraude: el nivel se deriva solo de
    score, tau y baja confianza, y se declara explícitamente que no es un
    veredicto sobre la imagen.
    """
    level = priority_for(score, threshold, low_confidence)
    margin = score - threshold
    reasons: list[str] = []
    if level == "critical":
        reasons.append(
            f"El score {score:.2f} supera tau {threshold:.2f} "
            f"(+{margin * 100:.1f} pts) y alcanza el corte crítico {CRITICAL_SCORE:.2f}."
        )
    elif level == "high":
        reasons.append(
            f"El score {score:.2f} supera tau {threshold:.2f} (+{margin * 100:.1f} pts), "
            f"pero no alcanza el corte crítico {CRITICAL_SCORE:.2f}."
        )
    elif level == "medium":
        if low_confidence:
            reasons.append(
                "El modelo quedó por debajo del piso de confianza: su resultado no es concluyente."
            )
        if score < threshold and score >= max(0.0, threshold - NEAR_THRESHOLD):
            reasons.append(
                f"El score {score:.2f} está a {-margin * 100:.1f} pts por debajo de "
                f"tau {threshold:.2f} (margen de {NEAR_THRESHOLD * 100:.0f} pts)."
            )
    else:
        reasons.append(
            f"El score {score:.2f} queda a {-margin * 100:.1f} pts por debajo de "
            f"tau {threshold:.2f} y el modelo no marcó baja confianza."
        )
    return {
        "level": level,
        "label": PRIORITY_LABELS[level],
        "rule": _PRIORITY_RULES[level],
        "reasons": reasons,
        "next_step": _PRIORITY_NEXT_STEPS[level],
        "inputs": {
            "score": round(float(score), 4),
            "threshold": round(float(threshold), 4),
            "low_confidence": bool(low_confidence),
        },
        "cutoffs": {"critical": CRITICAL_SCORE, "near_threshold": NEAR_THRESHOLD},
        "is_fraud_verdict": False,
    }


def load_audit(path: Path) -> list[dict[str, Any]]:
    """Lee el registro auditable y anota case_id, audit_line y prioridad."""
    records: list[dict[str, Any]] = []
    if not path.is_file():
        return records
    with path.open(encoding="utf-8") as handle:
        for index, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict) or "image_hash" not in item or "score" not in item:
                continue
            record = dict(item)
            record["audit_line"] = index
            record["case_id"] = case_id(record, index)
            record["priority"] = priority_for(
                float(record["score"]),
                float(record.get("threshold", 0.5)),
                bool(record.get("low_confidence")),
            )
            records.append(record)
    return records


def filter_cases(
    records: list[dict[str, Any]],
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    min_score: float | None = None,
    max_score: float | None = None,
    label: str | None = None,
) -> list[dict[str, Any]]:
    """Filtra por rango de fechas (AAAA-MM-DD), score y etiqueta."""
    selected = []
    for record in records:
        day = str(record.get("created_at", ""))[:10]
        score = float(record["score"])
        if date_from and day < date_from:
            continue
        if date_to and day > date_to:
            continue
        if min_score is not None and score < min_score:
            continue
        if max_score is not None and score > max_score:
            continue
        if label and record.get("label") != label:
            continue
        selected.append(record)
    return selected


def summarize_metrics(
    records: list[dict[str, Any]], latencies_ms: list[float] | None = None
) -> dict[str, Any]:
    """Agrega las metricas del piloto a partir del registro auditable."""
    total = len(records)
    scores = [float(r["score"]) for r in records]
    priorities = Counter(str(r["priority"]) for r in records)
    by_day = Counter(str(r.get("created_at", ""))[:10] for r in records)
    fake_by_day = Counter(
        str(r.get("created_at", ""))[:10] for r in records if r.get("label") == "fake"
    )
    score_bins = [0] * 10
    for score in scores:
        score_bins[min(9, int(score * 10))] += 1
    fake = sum(1 for r in records if r.get("label") == "fake")
    latencies = latencies_ms or []
    return {
        "cases": total,
        "fake": fake,
        "real": total - fake,
        "low_confidence": sum(1 for r in records if r.get("low_confidence")),
        "external": sum(1 for r in records if r.get("source") == "external"),
        "mean_score": round(statistics.fmean(scores), 4) if scores else None,
        "priority": {level: priorities.get(level, 0) for level in PRIORITY_ORDER},
        "score_bins": score_bins,
        "by_day": [
            {"date": day, "cases": count, "fake": fake_by_day.get(day, 0)}
            for day, count in sorted(by_day.items())
        ],
        "avg_latency_ms": round(statistics.fmean(latencies), 1) if latencies else None,
    }


def notes_path_for(audit_path: Path) -> Path:
    """Sidecar de observaciones junto al registro auditable."""
    return audit_path.parent / "notes.jsonl"


def load_notes(path: Path) -> dict[str, list[dict[str, Any]]]:
    """Agrupa las observaciones por case_id."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    if not path.is_file():
        return grouped
    with path.open(encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict) or not item.get("case_id") or not item.get("note"):
                continue
            grouped.setdefault(str(item["case_id"]), []).append(
                {"note": str(item["note"]), "created_at": item.get("created_at")}
            )
    return grouped


def append_note(path: Path, case: str, note: str) -> dict[str, Any]:
    """Valida y agrega una observacion del analista al sidecar."""
    clean_case = case.strip()
    clean_note = " ".join(note.split())
    if not clean_case.startswith("C-") or len(clean_case) < 10:
        raise ValueError("case_id invalido")
    if not clean_note:
        raise ValueError("la observacion esta vacia")
    if len(clean_note) > MAX_NOTE_LENGTH:
        raise ValueError(f"la observacion supera {MAX_NOTE_LENGTH} caracteres")
    entry = {
        "case_id": clean_case,
        "note": clean_note,
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry
