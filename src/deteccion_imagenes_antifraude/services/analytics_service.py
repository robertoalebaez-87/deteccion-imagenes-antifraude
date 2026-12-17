"""Inteligencia analitica de la plataforma antifraude.

Traduce los agregados SQL del repositorio a estructuras listas para los
tableros tipo Power BI: KPIs, distribuciones, series temporales, matrices de
riesgo, metricas supervisadas del modelo y actividad auditable.

El score sigue siendo una prioridad de revision: ninguna metrica de este
servicio decide fraude. La referencia supervisada es siempre la clasificacion
humana registrada en el caso.
"""

from __future__ import annotations

import json
import math
import random
import statistics
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..domain.clock import to_iso, utc_now
from ..domain.errors import ValidationError
from ..domain.models import Case
from ..repositories.analytics_repository import AnalyticsFilter, AnalyticsRepository
from ..repositories.case_repository import CaseQuery, CaseRepository
from ..settings import Settings

RISK_ORDER = ("critical", "high", "medium", "low")
STATUS_ORDER = ("pending", "in_review", "escalated", "closed", "definitive", "returned")
STATUS_LABELS = {
    "pending": "Pendiente",
    "in_review": "En revisión",
    "escalated": "Escalado",
    "closed": "Cerrado",
    "definitive": "Definitivo",
    "returned": "Devuelto",
}
RISK_LABELS = {
    "critical": "Crítico",
    "high": "Alto",
    "medium": "Medio",
    "low": "Bajo",
}
RISK_COLORS = {
    "critical": "#7c1018",
    "high": "#b05a12",
    "medium": "#d9b13b",
    "low": "#2f6b4f",
}
RESULT_COLORS = {"fake": "#a97c25", "real": "#2f6b4f"}

#: Minimo de casos para que las metricas de un split sean concluyentes.
MINIMUM_METRIC_SAMPLE = 30


class AnalyticsService:
    """Casos de uso de analitica avanzada sobre casos y auditoria."""

    def __init__(
        self,
        repository: AnalyticsRepository,
        cases: CaseRepository,
        settings: Settings,
        *,
        threshold_provider: Callable[[], float] | None = None,
    ) -> None:
        self._repository = repository
        self._cases = cases
        self._settings = settings
        # Fuente unica del umbral operativo (config/threshold.yaml en la app);
        # las pruebas pueden inyectar un proveedor determinista.
        self._threshold_provider = threshold_provider or (lambda: 0.5)

    # ------------------------------------------------------------- filtros
    def filters(
        self,
        *,
        days: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        risk: str | None = None,
        result: str | None = None,
        status: str | None = None,
        assigned_to: str | None = None,
    ) -> AnalyticsFilter:
        """Normaliza la ventana temporal y los segmentadores globales."""
        if date_from and date_to and date_from > date_to:
            raise ValidationError("date_from no puede ser posterior a date_to")
        start = date_from
        end = date_to
        if days is not None and start is None:
            today = datetime.now(UTC).date()
            start = (today - timedelta(days=max(1, min(days, 3650)) - 1)).isoformat()
        if start and not end:
            end = datetime.now(UTC).date().isoformat()
        return AnalyticsFilter(
            date_from=start,
            date_to=end,
            risk=risk,
            result=result,
            status=status,
            assigned_to=assigned_to,
        )

    # ------------------------------------------------------------ resumen
    def overview(self, filters: AnalyticsFilter) -> dict[str, Any]:
        """KPIs, distribuciones y senales de atencion del periodo."""
        totals = self._repository.totals(filters)
        today = self._repository.today_and_month(filters)
        total = _int(totals.get("total"))
        fake = _int(totals.get("fake"))
        real = _int(totals.get("real"))
        critical = _int(totals.get("critical"))
        definitive = _int(totals.get("definitive"))
        labeled = _int(totals.get("labeled"))
        open_cases = _int(totals.get("open_cases"))

        risk_rows = self._repository.by_dimension(filters, "risk_level")
        status_rows = self._repository.by_dimension(filters, "status")
        source_rows = self._repository.by_dimension(filters, "source")
        format_rows = self._repository.by_dimension(filters, "image_format")
        responsible_rows = self._repository.by_dimension(filters, "assigned_to_name")
        histogram = self._repository.score_histogram(filters, bins=20)
        coverage = self._repository.heatmap_coverage(filters)
        daily = self._repository.by_period(filters, "day")

        risk_distribution = _dimension_map(risk_rows, total, RISK_ORDER)
        status_distribution = _dimension_map(status_rows, total, STATUS_ORDER)

        attention = {
            "critical": self._summaries(
                filters,
                "risk_level = 'critical' AND status NOT IN ('closed', 'definitive')",
                limit=6,
            ),
            "low_confidence": self._summaries(filters, "low_confidence = 1", limit=6),
            "uncertain": self._summaries(
                filters,
                "ABS(score - threshold) <= 0.1 AND status NOT IN ('closed', 'definitive')",
                limit=6,
                order="ABS(score - threshold) ASC",
            ),
            "pending_validation": self._summaries(filters, "audit_validation = 'pending'", limit=6),
            "unassigned": self._summaries(
                filters,
                "assigned_to IS NULL AND status NOT IN ('closed', 'definitive')",
                limit=6,
                order="created_at ASC",
            ),
        }

        payload: dict[str, Any] = {
            "generated_at": to_iso(utc_now()),
            "filters": _filter_payload(filters),
            "kpis": {
                "total": total,
                "fake": fake,
                "real": real,
                "labeled": labeled,
                "open": open_cases,
                "closed": _int(totals.get("closed")),
                "definitive": definitive,
                "returned": _int(totals.get("returned")),
                "critical": critical,
                "high": _int(totals.get("high")),
                "medium": _int(totals.get("medium")),
                "low": _int(totals.get("low")),
                "assigned": _int(totals.get("assigned")),
                "low_confidence": _int(totals.get("low_confidence")),
                "external": _int(totals.get("external")),
                "pending_validation": _int(totals.get("pending_validation")),
                "rejected": _int(totals.get("rejected")),
                "avg_score": _round(totals.get("mean_score")),
                "min_score": _round(totals.get("min_score")),
                "max_score": _round(totals.get("max_score")),
                "avg_latency_ms": _round(totals.get("avg_latency_ms")),
                "avg_close_seconds": _round(totals.get("avg_close_seconds")),
                "avg_assignment_seconds": _round(totals.get("avg_assignment_seconds")),
                "fake_rate": _rate(fake, total),
                "critical_rate": _rate(critical, total),
                "resolution_rate": _rate(definitive, total),
                "label_coverage": _rate(labeled, total),
                "uncertainty_rate": _rate(_int(totals.get("low_confidence")), total),
                "today": today["today"],
                "today_fake": today["today_fake"],
                "today_critical": today["today_critical"],
                "month": today["month"],
                "month_fake": today["month_fake"],
                "month_critical": today["month_critical"],
            },
            "risk_distribution": risk_distribution,
            "status_distribution": status_distribution,
            "label_distribution": {"fake": fake, "real": real},
            "source_distribution": _rows_payload(source_rows, total),
            "format_distribution": _rows_payload(format_rows, total),
            "responsible_distribution": _rows_payload(responsible_rows, total),
            "score": {
                "histogram": histogram,
                "bins": histogram["labels"],
                "counts": histogram["counts"],
                "threshold": histogram["threshold"],
            },
            "coverage": coverage,
            "attention": attention,
            "daily": daily,
            "threshold": _round(self._threshold()),
        }
        payload["executive_summary"] = _executive_summary(
            payload["kpis"], risk_distribution, status_distribution
        )
        return payload

    # ------------------------------------------------------------ tendencia
    def trends(self, filters: AnalyticsFilter, period: str = "day") -> dict[str, Any]:
        """Series por periodo, variacion contra el periodo previo y pronostico."""
        if period not in {"day", "week", "month", "quarter"}:
            period = "day"
        series = {
            key: self._repository.by_period(filters, key)
            for key in ("day", "week", "month", "quarter")
        }
        daily = series["day"]
        comparison = self._compare(filters)
        anomalies = _anomalies(daily)
        forecast = _forecast(daily, periods=7)
        insights = _trend_insights(comparison, daily, anomalies)

        return {
            "generated_at": to_iso(utc_now()),
            "filters": _filter_payload(filters),
            "period": period,
            "series": series,
            "daily": daily,
            "comparison": comparison,
            "anomalies": anomalies,
            "forecast": forecast,
            "insights": insights,
        }

    def _compare(self, filters: AnalyticsFilter) -> dict[str, Any]:
        if not filters.date_from or not filters.date_to:
            return {"available": False, "current": {}, "previous": {}, "deltas": {}}
        try:
            start = date.fromisoformat(filters.date_from)
            end = date.fromisoformat(filters.date_to)
        except ValueError:
            return {"available": False, "current": {}, "previous": {}, "deltas": {}}
        span = max(1, (end - start).days + 1)
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=span - 1)
        current = self._repository.totals(filters)
        previous = self._repository.totals(
            filters.shifted(previous_start.isoformat(), previous_end.isoformat())
        )
        keys = ("total", "fake", "critical", "low_confidence", "open_cases", "definitive")
        deltas = {}
        for key in keys:
            current_value = _int(current.get(key))
            previous_value = _int(previous.get(key))
            change_rate = (
                _rate(current_value - previous_value, previous_value)
                if previous_value
                else (1.0 if current_value else 0.0)
            )
            deltas[key] = {
                "current": current_value,
                "previous": previous_value,
                "delta": current_value - previous_value,
                "change_rate": change_rate,
            }
        return {
            "available": True,
            "current_range": {"date_from": filters.date_from, "date_to": filters.date_to},
            "previous_range": {
                "date_from": previous_start.isoformat(),
                "date_to": previous_end.isoformat(),
            },
            "current": {key: _int(current.get(key)) for key in keys},
            "previous": {key: _int(previous.get(key)) for key in keys},
            "deltas": deltas,
        }

    # --------------------------------------------------------------- riesgo
    def risk(self, filters: AnalyticsFilter) -> dict[str, Any]:
        """Concentracion de riesgo, incertidumbre y colas de trabajo."""
        totals = self._repository.totals(filters)
        total = _int(totals.get("total"))
        matrix = self._repository.risk_matrix(filters)
        histogram = self._repository.score_histogram(filters, bins=20)
        risk_rows = self._repository.by_dimension(filters, "risk_level")
        status_rows = self._repository.by_dimension(filters, "status")
        responsible = self._repository.by_dimension(filters, "assigned_to_name")
        reassignments = self._repository.reassignments()
        reassignment_ids = [item["case_id"] for item in reassignments if item["case_id"]]
        low_confidence = self._summaries(filters, "low_confidence = 1", limit=8)
        uncertain = self._summaries(
            filters,
            "ABS(score - threshold) <= 0.1 AND status NOT IN ('closed', 'definitive')",
            limit=8,
            order="ABS(score - threshold) ASC",
        )
        critical = self._summaries(
            filters,
            "risk_level = 'critical' AND status NOT IN ('closed', 'definitive')",
            limit=8,
            order="score DESC",
        )
        pending_validation = self._summaries(filters, "audit_validation = 'pending'", limit=8)
        unassigned = self._summaries(
            filters,
            "assigned_to IS NULL AND status NOT IN ('closed', 'definitive')",
            limit=8,
            order="created_at ASC",
        )
        band = self._repository.count_cases(
            filters,
            "ABS(score - threshold) <= 0.1 AND status NOT IN ('closed', 'definitive')",
        )

        return {
            "generated_at": to_iso(utc_now()),
            "filters": _filter_payload(filters),
            "totals": {
                "total": total,
                "critical": _int(totals.get("critical")),
                "high": _int(totals.get("high")),
                "medium": _int(totals.get("medium")),
                "low": _int(totals.get("low")),
                "low_confidence": _int(totals.get("low_confidence")),
                "pending_validation": _int(totals.get("pending_validation")),
                "unassigned": self._repository.count_cases(
                    filters, "assigned_to IS NULL AND status NOT IN ('closed', 'definitive')"
                ),
                "uncertain": band,
                "uncertainty_rate": _rate(_int(totals.get("low_confidence")), total),
                "critical_rate": _rate(_int(totals.get("critical")), total),
            },
            "risk_distribution": _dimension_map(risk_rows, total, RISK_ORDER),
            "status_distribution": _dimension_map(status_rows, total, STATUS_ORDER),
            "matrix": _risk_matrix(matrix),
            "score": histogram,
            "responsible": _rows_payload(responsible, total),
            "reassignments": reassignments[:8],
            "reassignment_cases": self._summaries_by_ids(reassignment_ids[:8]),
            "queues": {
                "critical": critical,
                "low_confidence": low_confidence,
                "uncertain": uncertain,
                "pending_validation": pending_validation,
                "unassigned": unassigned,
            },
        }

    # ---------------------------------------------------------------- modelo
    def model(self, filters: AnalyticsFilter) -> dict[str, Any]:
        """Metricas supervisadas: confusion, acuerdo y calibracion."""
        labels = self._repository.labels(filters)
        confusion = _confusion(labels)
        total = confusion["total"]
        calibration = self._repository.calibration(filters)
        coverage = self._repository.heatmap_coverage(filters)
        disagreement_ids = self._repository.case_ids(
            filters,
            extra="decision IS NOT NULL AND result != decision",
            order="ABS(score - threshold) DESC",
            limit=8,
        )
        low_confidence_ids = self._repository.case_ids(
            filters, extra="low_confidence = 1", order="score ASC", limit=8
        )
        total_cases = _int(self._repository.totals(filters).get("total"))

        metrics = confusion["metrics"]
        reviewers = _reviewers_payload(self._repository.reviewers(filters))
        uncertainty = _bootstrap_intervals(labels)
        calibration_quality = _calibration_quality(calibration, labels)
        insights = _model_insights(metrics, total, total_cases, calibration)
        insights += _uncertainty_insights(uncertainty)
        insights += _calibration_quality_insights(calibration_quality)
        insights += _reviewer_insights(reviewers)
        return {
            "generated_at": to_iso(utc_now()),
            "filters": _filter_payload(filters),
            "coverage": {
                "total": total_cases,
                "labeled": total,
                "label_rate": _rate(total, total_cases),
                "heatmaps": coverage,
            },
            "confusion": confusion,
            "by_source": _confusion_by_source(labels),
            "calibration": _calibration_payload(calibration),
            "calibration_quality": calibration_quality,
            "uncertainty": uncertainty,
            "reviewers": reviewers,
            "reviewer_summary": _reviewer_summary(reviewers),
            "frozen": _frozen_report(),
            "disagreements": self._summaries_by_ids(disagreement_ids),
            "low_confidence": self._summaries_by_ids(low_confidence_ids),
            "insights": insights,
        }

    # ---------------------------------------------------------------- deriva
    def drift(self, filters: AnalyticsFilter) -> dict[str, Any]:
        """Deriva del score frente al periodo anterior de igual duración.

        PSI mide el cambio de distribución por tramos y KS la máxima distancia
        entre las distribuciones acumuladas. Con menos de 10 casos por periodo
        no se calcula: se declara la muestra insuficiente.
        """
        today = datetime.now(UTC).date()
        start_date = _parse_date(filters.date_from) or (today - timedelta(days=29))
        end_date = _parse_date(filters.date_to) or today
        if end_date < start_date:
            raise ValidationError("date_from no puede ser posterior a date_to")
        span = (end_date - start_date).days + 1
        current_start = datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC)
        current_end = current_start + timedelta(days=span)
        previous_start = current_start - timedelta(days=span)
        current = self._repository.scores_between(to_iso(current_start), to_iso(current_end))
        previous = self._repository.scores_between(to_iso(previous_start), to_iso(current_start))
        minimum = 10
        payload: dict[str, Any] = {
            "available": bool(current) and bool(previous),
            "insufficient": len(current) < minimum or len(previous) < minimum,
            "minimum_sample": minimum,
            "period": {
                "date_from": start_date.isoformat(),
                "date_to": end_date.isoformat(),
                "days": span,
            },
            "previous_period": {
                "date_from": previous_start.date().isoformat(),
                "date_to": (current_start - timedelta(days=1)).date().isoformat(),
                "days": span,
            },
            "current": {"total": len(current), "mean_score": _mean_value(current)},
            "previous": {"total": len(previous), "mean_score": _mean_value(previous)},
            "psi": None,
            "ks": None,
            "level": None,
            "label": None,
            "interpretation": None,
            "bins": [],
        }
        if payload["insufficient"]:
            payload["interpretation"] = (
                f"Muestra insuficiente: se necesitan al menos {minimum} casos por "
                f"periodo (actual {len(current)}, anterior {len(previous)})."
            )
            return payload
        expected = _score_bins(previous)
        actual = _score_bins(current)
        psi = _psi(expected, actual)
        ks = _ks(previous, current)
        level, label, interpretation = _drift_level(psi, ks)
        payload.update(psi=psi, ks=ks, level=level, label=label, interpretation=interpretation)
        payload["bins"] = [
            {
                "label": f"{index / 10:.1f}-{(index + 1) / 10:.1f}",
                "previous": expected[index],
                "current": actual[index],
            }
            for index in range(10)
        ]
        return payload

    # -------------------------------------------------------------- auditoria
    def audit(
        self, *, days: int | None = 30, date_from: str | None = None, date_to: str | None = None
    ) -> dict[str, Any]:
        """Resumen del historial inmutable, actividad y linea de tiempo."""
        start = date_from
        end = date_to
        if days is not None and start is None:
            today = datetime.now(UTC).date()
            start = (today - timedelta(days=max(1, min(days, 3650)) - 1)).isoformat()
        if start and not end:
            end = datetime.now(UTC).date().isoformat()
        summary = self._repository.audit_summary(date_from=start, date_to=end)
        heatmap = self._repository.activity_heatmap(date_from=start, date_to=end)
        return {
            "generated_at": to_iso(utc_now()),
            "range": {"date_from": start, "date_to": end, "days": days},
            "total": summary["total"],
            "by_action": _audit_breakdown(summary["by_action"], summary["total"]),
            "by_actor": _audit_breakdown(summary["by_actor"], summary["total"]),
            "by_day": summary["by_day"],
            "by_hour": summary["by_hour"],
            "activity_heatmap": _heatmap_payload(heatmap),
            "recent": summary["recent"],
        }

    # -------------------------------------------------------------- exportar
    def export_rows(self, filters: AnalyticsFilter) -> list[dict[str, Any]]:
        """Filas normalizadas para Excel/CSV y reportes ejecutivos."""
        cases = self._cases.iter_all(_case_query(filters, page_size=10_000))
        return [_case_row(case) for case in cases]

    def frozen_report(self) -> dict[str, Any]:
        """Evaluacion congelada publicada o su ausencia declarada."""
        return _frozen_report()

    def threshold_summary(self) -> dict[str, Any]:
        """Umbral operativo frente al del reporte congelado."""
        return threshold_summary(self._threshold(), _frozen_report())

    # ------------------------------------------------------------ internos
    def _threshold(self) -> float:
        try:
            return float(self._threshold_provider())
        except (TypeError, ValueError):
            return 0.5

    def _summaries(
        self,
        filters: AnalyticsFilter,
        extra: str,
        *,
        limit: int = 6,
        order: str = "created_at DESC",
    ) -> list[dict[str, Any]]:
        ids = self._repository.case_ids(filters, extra=extra, order=order, limit=limit)
        return self._summaries_by_ids(ids)

    def _summaries_by_ids(self, ids: list[str]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for case_id in ids:
            case = self._cases.get(case_id)
            if case is not None:
                rows.append(case.as_summary())
        return rows


# --------------------------------------------------------------- utilidades
def _case_query(filters: AnalyticsFilter, *, page_size: int = 1) -> CaseQuery:
    return CaseQuery(
        status=filters.status,
        risk=filters.risk,
        result=filters.result,
        date_from=filters.date_from,
        date_to=filters.date_to,
        assigned_to=filters.assigned_to,
        page=1,
        page_size=page_size,
    )


def _case_row(case: Case) -> dict[str, Any]:
    return {
        "caso": case.id,
        "creado": case.created_at.isoformat(),
        "actualizado": case.updated_at.isoformat(),
        "estado": case.status.label,
        "riesgo": case.risk_level.label,
        "resultado_modelo": case.result.label,
        "score": round(case.score, 4),
        "umbral": round(case.threshold, 4),
        "baja_confianza": "sí" if case.low_confidence else "no",
        "modelo": case.model_version,
        "formato": case.image_format,
        "fuente": case.source,
        "procedencia": case.evidence_source.value,
        "asignado": case.assigned_to_name or "",
        "correo_responsable": case.assigned_to or "",
        "clasificacion_humana": case.decision.label if case.decision else "",
        "validacion_auditor": case.audit_validation.label if case.audit_validation else "",
        "cerrado_en": case.closed_at.isoformat() if case.closed_at else "",
        "latencia_ms": round(case.latency_ms, 2) if case.latency_ms is not None else "",
        "hash_sha256": case.image_hash,
        "archivo": case.image_filename,
    }


def _filter_payload(filters: AnalyticsFilter) -> dict[str, Any]:
    return {
        "date_from": filters.date_from,
        "date_to": filters.date_to,
        "risk": filters.risk,
        "result": filters.result,
        "status": filters.status,
        "assigned_to": filters.assigned_to,
    }


def _row_key(row: dict[str, Any]) -> str:
    key = row.get("key")
    if key in (None, "", "sin_dato"):
        return "sin_dato"
    return str(key)


def _rows_payload(rows: list[dict[str, Any]], total: int) -> list[dict[str, Any]]:
    return [
        {
            "key": _row_key(row),
            "label": _dimension_label(_row_key(row)),
            "total": _int(row.get("total")),
            "fake": _int(row.get("fake")),
            "real": _int(row.get("real")),
            "mean_score": _round(row.get("mean_score")),
            "share": _rate(_int(row.get("total")), total),
        }
        for row in rows
    ]


def _dimension_map(
    rows: list[dict[str, Any]], total: int, order: tuple[str, ...] = ()
) -> dict[str, Any]:
    indexed = {_row_key(row): row for row in rows}
    ordered: dict[str, Any] = {}
    for key in order:
        row = indexed.get(key, {})
        ordered[key] = {
            "key": key,
            "label": _dimension_label(key),
            "total": _int(row.get("total")),
            "fake": _int(row.get("fake")),
            "real": _int(row.get("real")),
            "share": _rate(_int(row.get("total")), total),
            "color": RISK_COLORS.get(key),
        }
    for key, row in indexed.items():
        if key in ordered:
            continue
        ordered[key] = {
            "key": key,
            "label": _dimension_label(key),
            "total": _int(row.get("total")),
            "fake": _int(row.get("fake")),
            "real": _int(row.get("real")),
            "share": _rate(_int(row.get("total")), total),
            "color": None,
        }
    return ordered


def _dimension_label(key: str) -> str:
    return (
        STATUS_LABELS.get(key)
        or RISK_LABELS.get(key)
        or {
            "real": "Real",
            "fake": "Fake",
            "local": "Archivo local",
            "external": "URL externa",
            "sin_dato": "Sin dato",
        }.get(key, key)
    )


def _executive_summary(
    kpis: dict[str, Any],
    risk_distribution: dict[str, Any],
    status_distribution: dict[str, Any],
) -> dict[str, Any]:
    """Lectura ejecutiva determinista de los indicadores del periodo.

    Solo reformula cifras ya calculadas: no infiere fraude ni usa un modelo de
    lenguaje. Sin casos, lo declara en lugar de inventar una conclusión.
    """
    total = _int(kpis.get("total"))
    if total == 0:
        return {
            "headline": "No hay casos que coincidan con los filtros del periodo.",
            "bullets": ["Ajusta los filtros o analiza una nueva imagen para empezar."],
            "source": "rules",
            "empty": True,
            "generated_at": to_iso(utc_now()),
        }
    fake = _int(kpis.get("fake"))
    critical = _int(kpis.get("critical"))
    headline = (
        f"En el periodo se registraron {total} casos: {fake} Fake "
        f"({_percent(kpis.get('fake_rate'))}) y {critical} con prioridad crítica "
        f"({_percent(kpis.get('critical_rate'))})."
    )
    bullets: list[str] = []
    if kpis.get("avg_score") is not None:
        latency = kpis.get("avg_latency_ms")
        latency_text = f" y latencia media {float(latency):.0f} ms" if latency is not None else ""
        bullets.append(f"Score promedio {float(kpis['avg_score']):.2f}{latency_text}.")
    bullets.append(
        f"{_int(kpis.get('open'))} casos abiertos, {_int(kpis.get('pending_validation'))} "
        "pendientes de validación del auditor y "
        f"{_int(kpis.get('labeled'))} con clasificación humana "
        f"({_percent(kpis.get('label_coverage'))} de cobertura)."
    )
    top_risk = _top_dimension(risk_distribution)
    if top_risk is not None:
        bullets.append(
            f"La mayor cola está en riesgo {top_risk['label']} ({top_risk['total']} casos)."
        )
    top_status = _top_dimension(status_distribution)
    if top_status is not None:
        bullets.append(
            f"El estado más frecuente es {top_status['label']} ({top_status['total']} casos)."
        )
    if _int(kpis.get("low_confidence")):
        bullets.append(
            f"{_int(kpis['low_confidence'])} casos de baja confianza requieren lectura "
            "cuidadosa antes de decidir."
        )
    return {
        "headline": headline,
        "bullets": bullets[:5],
        "source": "rules",
        "empty": False,
        "generated_at": to_iso(utc_now()),
    }


def _top_dimension(distribution: dict[str, Any]) -> dict[str, Any] | None:
    """Fila con más casos de una distribución; None si todas están vacías."""
    rows = [
        row for row in distribution.values() if isinstance(row, dict) and _int(row.get("total"))
    ]
    return max(rows, key=lambda row: _int(row.get("total")), default=None)


def _percent(value: object) -> str:
    """Tasa 0..1 como porcentaje legible; un valor ausente no se inventa."""
    try:
        return f"{float(value) * 100:.1f} %"
    except (TypeError, ValueError):
        return "sin dato"


def _risk_matrix(rows: list[dict[str, Any]]) -> dict[str, Any]:
    indexed = {(str(row["risk_level"]), str(row["status"])): _int(row["total"]) for row in rows}
    return {
        "risk_levels": list(RISK_ORDER),
        "statuses": list(STATUS_ORDER),
        "cells": [
            {
                "risk_level": risk,
                "status": status,
                "total": indexed.get((risk, status), 0),
            }
            for risk in RISK_ORDER
            for status in STATUS_ORDER
        ],
        "max": max(indexed.values(), default=0),
    }


def _confusion(labels: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    for row in labels:
        result = str(row.get("result") or "")
        decision = str(row.get("decision") or "")
        if decision not in {"real", "fake"}:
            continue
        if result == "fake" and decision == "fake":
            tp += 1
        elif result == "fake" and decision == "real":
            fp += 1
        elif result == "real" and decision == "fake":
            fn += 1
        elif result == "real" and decision == "real":
            tn += 1
    total = tp + fp + fn + tn
    precision = _rate(tp, tp + fp)
    recall = _rate(tp, tp + fn)
    accuracy = _rate(tp + tn, total)
    specificity = _rate(tn, tn + fp)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0
    return {
        "total": total,
        "matrix": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "rows": ["fake", "real"],
            "columns": ["fake", "real"],
            "values": [[tp, fn], [fp, tn]],
        },
        "metrics": {
            "accuracy": accuracy,
            "precision": precision,
            "recall": recall,
            "specificity": specificity,
            "f1": f1,
            "agreement_rate": accuracy,
            "error_rate": _rate(fp + fn, total),
        },
    }


def _confusion_by_source(labels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Metricas supervisadas separadas por origen de la inferencia."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in labels:
        source = str(row.get("source") or "local")
        grouped.setdefault(source, []).append(row)
    payload: list[dict[str, Any]] = []
    for source, rows in sorted(grouped.items()):
        result = _confusion(rows)
        payload.append(
            {
                "source": source,
                "label": "Externo (MaaS)" if source == "external" else "Local",
                "total": result["total"],
                "matrix": result["matrix"],
                "metrics": result["metrics"],
            }
        )
    return payload


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def _bootstrap_intervals(
    labels: list[dict[str, Any]],
    *,
    iterations: int = 500,
    seed: int = 20261213,
) -> dict[str, Any]:
    """Intervalo de confianza percentil para metricas binarias.

    Con pocos casos las métricas puntuales engañan; el intervalo hace visible
    la incertidumbre. Es determinista (semilla fija) para que el tablero no
    cambie entre consultas idénticas.
    """
    pairs = [
        (str(row.get("result") or ""), str(row.get("decision") or ""))
        for row in labels
        if str(row.get("result") or "") in {"real", "fake"}
        and str(row.get("decision") or "") in {"real", "fake"}
    ]
    if len(pairs) < 5:
        return {
            "method": "bootstrap percentil",
            "iterations": 0,
            "level": 0.95,
            "metrics": {},
            "insufficient": True,
        }
    rng = random.Random(seed)
    samples: dict[str, list[float]] = {"accuracy": [], "recall": [], "precision": [], "fpr": []}
    total = len(pairs)
    for _ in range(iterations):
        draw = [pairs[rng.randrange(total)] for _ in range(total)]
        tp = sum(1 for result, decision in draw if result == "fake" and decision == "fake")
        fp = sum(1 for result, decision in draw if result == "real" and decision == "fake")
        fn = sum(1 for result, decision in draw if result == "fake" and decision == "real")
        tn = sum(1 for result, decision in draw if result == "real" and decision == "real")
        samples["accuracy"].append((tp + tn) / total)
        samples["recall"].append(tp / (tp + fn) if tp + fn else 0.0)
        samples["precision"].append(tp / (tp + fp) if tp + fp else 0.0)
        samples["fpr"].append(fp / (fp + tn) if fp + tn else 0.0)
    return {
        "method": "bootstrap percentil",
        "iterations": iterations,
        "level": 0.95,
        "metrics": {
            key: [round(_percentile(values, 0.025), 4), round(_percentile(values, 0.975), 4)]
            for key, values in samples.items()
        },
        "insufficient": False,
    }


def _calibration_quality(
    calibration: list[dict[str, Any]], labels: list[dict[str, Any]]
) -> dict[str, Any]:
    """ECE (error de calibracion esperado) y Brier del score."""
    total = sum(_int(row.get("total")) for row in calibration)
    ece = 0.0
    if total:
        ece = sum(
            _int(row.get("total"))
            / total
            * abs(float(row.get("fake_rate") or 0.0) - float(row.get("mean_score") or 0.0))
            for row in calibration
        )
    errors: list[float] = []
    for row in labels:
        decision = str(row.get("decision") or "")
        if decision not in {"real", "fake"}:
            continue
        try:
            score = float(row.get("score") or 0.0)
        except (TypeError, ValueError):
            continue
        target = 1.0 if decision == "fake" else 0.0
        errors.append((score - target) ** 2)
    return {
        "ece": round(ece, 4),
        "brier": round(statistics.fmean(errors), 4) if errors else None,
        "bins": len(calibration),
        "labeled": len(errors),
    }


def _kappa(agreement: int, total: int, human_fake: int, model_fake: int) -> float | None:
    """Kappa de Cohen entre el modelo y el revisor (variables binarias)."""
    if not total:
        return None
    observed = agreement / total
    human = human_fake / total
    model = model_fake / total
    expected = human * model + (1 - human) * (1 - model)
    if expected >= 1:
        return None
    return round((observed - expected) / (1 - expected), 4)


def _reviewers_payload(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normaliza los agregados por revisor y calcula su acuerdo corregido."""
    payload: list[dict[str, Any]] = []
    for row in rows:
        labeled = _int(row.get("labeled"))
        agreement = _int(row.get("agreement"))
        confirmed = _int(row.get("confirmed"))
        rejected = _int(row.get("rejected"))
        audited = confirmed + rejected
        payload.append(
            {
                "email": str(row.get("email") or ""),
                "name": str(row.get("name") or row.get("email") or ""),
                "labeled": labeled,
                "agreement": agreement,
                "agreement_rate": _rate(agreement, labeled),
                "overrides": _int(row.get("overrides")),
                "override_rate": _rate(_int(row.get("overrides")), labeled),
                "kappa": _kappa(
                    agreement,
                    labeled,
                    _int(row.get("fake")),
                    _int(row.get("model_fake")),
                ),
                "fake_rate": _rate(_int(row.get("fake")), labeled),
                "model_fake_rate": _rate(_int(row.get("model_fake")), labeled),
                "low_confidence": _int(row.get("low_confidence")),
                "low_confidence_rate": _rate(_int(row.get("low_confidence")), labeled),
                "mean_score": _round(row.get("mean_score")),
                "mean_override_score": _round(row.get("mean_override_score")),
                "confirmed": confirmed,
                "rejected": rejected,
                "pending": _int(row.get("pending")),
                "audit_confirmation_rate": _rate(confirmed, audited) if audited else None,
                "avg_decision_seconds": _round(row.get("avg_decision_seconds")),
            }
        )
    return payload


def _reviewer_summary(reviewers: list[dict[str, Any]]) -> dict[str, Any]:
    labeled = sum(item["labeled"] for item in reviewers)
    agreement = sum(item["agreement"] for item in reviewers)
    kappas = [item["kappa"] for item in reviewers if item["kappa"] is not None]
    return {
        "reviewers": len(reviewers),
        "labeled": labeled,
        "agreement_rate": _rate(agreement, labeled),
        "mean_kappa": round(statistics.fmean(kappas), 4) if kappas else None,
        "overrides": sum(item["overrides"] for item in reviewers),
        "min_reliable_sample": 30,
        "small_sample": labeled < 30,
    }


def _uncertainty_insights(uncertainty: dict[str, Any]) -> list[str]:
    metrics = uncertainty.get("metrics") or {}
    if uncertainty.get("insufficient") or not metrics:
        return []
    accuracy = metrics.get("accuracy") or [0.0, 0.0]
    recall = metrics.get("recall") or [0.0, 0.0]
    return [
        f"IC 95 % (bootstrap): exactitud {accuracy[0] * 100:.0f}-{accuracy[1] * 100:.0f} %, "
        f"exhaustividad Fake {recall[0] * 100:.0f}-{recall[1] * 100:.0f} %. Un rango amplio "
        "significa que aún no se pueden sacar conclusiones firmes."
    ]


def _calibration_quality_insights(quality: dict[str, Any]) -> list[str]:
    ece = quality.get("ece")
    if ece is None or not quality.get("labeled"):
        return []
    if ece >= 0.15:
        return [
            f"ECE {ece:.2f}: el score está descalibrado; no interpretes 0.8 como "
            "80 % de probabilidad de Fake, solo como prioridad de revisión."
        ]
    return []


def _reviewer_insights(reviewers: list[dict[str, Any]]) -> list[str]:
    if not reviewers:
        return []
    total = sum(item["labeled"] for item in reviewers)
    if total < 30:
        return [
            f"Solo hay {total} decisiones humanas: la comparación entre revisores "
            "todavía no es fiable (se recomiendan 30 o más por revisor)."
        ]
    insights: list[str] = []
    for item in reviewers:
        if item["labeled"] >= 10 and item["agreement_rate"] < 0.5:
            insights.append(
                f"{item['name']} coincide con el modelo en "
                f"{item['agreement_rate'] * 100:.0f} % de {item['labeled']} casos: "
                "conviene revisar sus criterios o su calibración."
            )
        if item["labeled"] >= 10 and item["low_confidence_rate"] >= 0.5:
            insights.append(
                f"{item['name']} decidió sobre {item['low_confidence']} casos de baja "
                "confianza; verifica que el detalle del caso se haya revisado."
            )
    return insights


def _frozen_report() -> dict[str, Any]:
    """Lee la evaluacion congelada si fue publicada; nunca la inventa."""
    path = Path("reports/test_frozen.json")
    if not path.is_file():
        return {"available": False, "path": path.as_posix()}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"available": False, "path": path.as_posix(), "error": "ilegible"}
    test = data.get("test") if isinstance(data.get("test"), dict) else {}
    required = {"total", "recall_fake", "fpr_real", "accuracy", "confusion_matrix"}
    if not isinstance(data, dict) or not required <= set(test):
        return {"available": False, "path": path.as_posix(), "error": "esquema invalido"}
    total = _int(test.get("total"))
    return {
        "available": True,
        "path": path.as_posix(),
        "threshold": data.get("threshold"),
        "calibrated_on": data.get("calibrated_on"),
        "target_recall": data.get("target_recall"),
        "max_fpr": data.get("max_fpr"),
        "feasible": data.get("feasible"),
        "total": total,
        "sample_size": total,
        "minimum_sample": MINIMUM_METRIC_SAMPLE,
        # Con pocas muestras el porcentaje es anecdota, no desempeno medido.
        "conclusive": total >= MINIMUM_METRIC_SAMPLE,
        "recall_fake": test.get("recall_fake"),
        "fpr_real": test.get("fpr_real"),
        "accuracy": test.get("accuracy"),
        "confusion_matrix": test.get("confusion_matrix"),
    }


def threshold_summary(active: float, frozen: dict[str, Any]) -> dict[str, Any]:
    """Compara el umbral operativo con el congelado y resume su consistencia.

    Devuelve ``consistent=None`` cuando no hay reporte congelado legible: la
    ausencia de evidencia no se interpreta como coincidencia.
    """
    frozen_threshold: float | None = None
    if frozen.get("available"):
        try:
            frozen_threshold = float(frozen.get("threshold"))
        except (TypeError, ValueError):
            frozen_threshold = None
    consistent: bool | None = None
    if frozen_threshold is not None:
        consistent = abs(frozen_threshold - float(active)) < 1e-6
    return {
        "active": round(float(active), 4),
        "frozen": round(frozen_threshold, 6) if frozen_threshold is not None else None,
        "consistent": consistent,
    }


def _calibration_payload(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for row in rows:
        total = _int(row.get("total"))
        fake = _int(row.get("fake"))
        payload.append(
            {
                "bin": _int(row.get("bin")),
                "total": total,
                "mean_score": _round(row.get("mean_score")),
                "fake_rate": _rate(fake, total),
                "real_rate": _rate(_int(row.get("real")), total),
            }
        )
    return payload


def _audit_breakdown(rows: list[dict[str, Any]], total: int) -> list[dict[str, Any]]:
    return [
        {
            "key": str(row.get("action") or row.get("actor") or ""),
            "label": str(row.get("action_label") or row.get("actor_name") or ""),
            "total": _int(row.get("total")),
            "share": _rate(_int(row.get("total")), total),
        }
        for row in rows
    ]


def _heatmap_payload(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grid = [[0 for _ in range(24)] for _ in range(7)]
    for row in rows:
        weekday = int(row.get("weekday") or 0)
        hour = int(row.get("hour") or 0)
        if 0 <= weekday < 7 and 0 <= hour < 24:
            grid[weekday][hour] = _int(row.get("total"))
    return {
        "weekdays": ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"],
        "hours": list(range(24)),
        "values": grid,
        "max": max((max(line, default=0) for line in grid), default=0),
    }


def _anomalies(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    values = [_int(row.get("total")) for row in rows]
    if len(values) < 4:
        return []
    mean = statistics.fmean(values)
    deviation = statistics.pstdev(values)
    if deviation == 0:
        return []
    result: list[dict[str, Any]] = []
    for row, value in zip(rows, values, strict=True):
        z = (value - mean) / deviation
        if abs(z) >= 2:
            result.append(
                {
                    "bucket": str(row.get("bucket") or row.get("day") or ""),
                    "total": value,
                    "z_score": round(z, 2),
                    "direction": "up" if z > 0 else "down",
                }
            )
    return result[:12]


def _forecast(rows: list[dict[str, Any]], *, periods: int = 7) -> list[dict[str, Any]]:
    points = [
        (_int(row.get("total")), str(row.get("bucket") or row.get("day") or "")) for row in rows
    ][-14:]
    if len(points) < 4:
        return []
    values = [point[0] for point in points]
    n = len(values)
    mean_x = (n - 1) / 2
    mean_y = statistics.fmean(values)
    denominator = sum((index - mean_x) ** 2 for index in range(n))
    slope = (
        sum((index - mean_x) * (value - mean_y) for index, value in enumerate(values)) / denominator
        if denominator
        else 0.0
    )
    intercept = mean_y - slope * mean_x
    last = points[-1][1]
    try:
        last_date = date.fromisoformat(last[:10])
    except ValueError:
        return []
    forecast = []
    for step in range(1, periods + 1):
        estimate = max(0.0, intercept + slope * (n - 1 + step))
        forecast.append(
            {
                "bucket": (last_date + timedelta(days=step)).isoformat(),
                "total": round(estimate, 2),
                "lower": round(max(0.0, estimate * 0.75), 2),
                "upper": round(estimate * 1.25, 2),
            }
        )
    return forecast


def _trend_insights(
    comparison: dict[str, Any],
    daily: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
) -> list[str]:
    insights: list[str] = []
    if comparison.get("available"):
        deltas = comparison["deltas"]
        for key, label in (
            ("total", "El volumen de casos"),
            ("fake", "Los casos Fake"),
            ("critical", "Los casos críticos"),
            ("low_confidence", "Los casos de baja confianza"),
        ):
            item = deltas.get(key, {})
            change = item.get("change_rate", 0.0)
            if item.get("previous", 0) == 0 and item.get("current", 0) == 0:
                continue
            direction = "aumentó" if change >= 0 else "disminuyó"
            insights.append(
                f"{label} {direction} {abs(change) * 100:.1f} % frente al periodo anterior "
                f"({item.get('current', 0)} vs. {item.get('previous', 0)})."
            )
    if anomalies:
        top = anomalies[0]
        insights.append(
            f"Se detectó un pico {'al alza' if top['direction'] == 'up' else 'a la baja'} "
            f"el {top['bucket']} con {top['total']} casos (z={top['z_score']})."
        )
    if not insights:
        insights.append("No hay variaciones significativas en la ventana analizada.")
    return insights


def _model_insights(
    metrics: dict[str, Any],
    labeled: int,
    total: int,
    calibration: list[dict[str, Any]],
) -> list[str]:
    if not labeled:
        return [
            "Aún no hay clasificaciones humanas registradas: la matriz de confusión "
            "se completará al cerrar casos con decisión Real/Fake."
        ]
    insights = [
        f"El modelo coincide con la clasificación humana en "
        f"{metrics['agreement_rate'] * 100:.1f} % de {labeled} casos etiquetados.",
        f"Precisión Fake {metrics['precision'] * 100:.1f} % · "
        f"exhaustividad {metrics['recall'] * 100:.1f} % · F1 {metrics['f1'] * 100:.1f} %.",
    ]
    if labeled < max(10, total * 0.2):
        insights.append(
            "La cobertura de etiquetas es baja; interpreta las métricas como preliminares."
        )
    populated = [row for row in calibration if _int(row.get("total")) >= 3]
    if populated:

        def calibration_gap(row: dict[str, Any]) -> float:
            return abs(float(row.get("mean_score") or 0) - float(row.get("fake_rate") or 0))

        extremes = max(populated, key=calibration_gap)
        gap = calibration_gap(extremes)
        if gap >= 0.25:
            insights.append(
                "Hay desviación de calibración en el tramo de score "
                f"{extremes.get('bin')}: la tasa Fake observada difiere "
                f"{gap * 100:.1f} puntos del score medio."
            )
    return insights


def _int(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _round(value: object) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _rate(part: int, total: int) -> float:
    return round(part / total, 4) if total else 0.0


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _mean_value(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 4) if values else None


def _score_bins(scores: list[float], bins: int = 10) -> list[int]:
    counts = [0] * bins
    for score in scores:
        index = min(bins - 1, max(0, int(float(score) * bins)))
        counts[index] += 1
    return counts


def _psi(expected: list[int], actual: list[int]) -> float:
    """Population Stability Index con suavizado para tramos vacíos."""
    expected_total = sum(expected) or 1
    actual_total = sum(actual) or 1
    value = 0.0
    for previous, current in zip(expected, actual, strict=True):
        previous_share = max(previous / expected_total, 1e-4)
        current_share = max(current / actual_total, 1e-4)
        value += (current_share - previous_share) * math.log(current_share / previous_share)
    return round(value, 4)


def _ks(previous: list[float], current: list[float]) -> float:
    """Estadístico Kolmogorov-Smirnov entre dos muestras de score."""
    if not previous or not current:
        return 0.0
    first, second = sorted(previous), sorted(current)
    i = j = 0
    distance = 0.0
    while i < len(first) or j < len(second):
        value = min(
            first[i] if i < len(first) else 2.0,
            second[j] if j < len(second) else 2.0,
        )
        while i < len(first) and first[i] <= value:
            i += 1
        while j < len(second) and second[j] <= value:
            j += 1
        distance = max(distance, abs(i / len(first) - j / len(second)))
    return round(distance, 4)


def _drift_level(psi: float, ks: float) -> tuple[str, str, str]:
    """Interpretación cualitativa con los cortes habituales de PSI."""
    if psi >= 0.25 or ks >= 0.2:
        return (
            "high",
            "Deriva significativa",
            "La distribución del score cambió frente al periodo anterior. Revisa el modelo, "
            "los datos de entrada o el umbral antes de sacar conclusiones.",
        )
    if psi >= 0.1 or ks >= 0.1:
        return (
            "warning",
            "Deriva moderada",
            "Hay un cambio apreciable en la distribución del score. Vigila la calibración y "
            "contrástala con la clasificación humana.",
        )
    return (
        "ok",
        "Sin deriva relevante",
        "La distribución del score se mantiene estable frente al periodo anterior.",
    )
