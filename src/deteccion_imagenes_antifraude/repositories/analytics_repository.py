"""Consultas agregadas para la plataforma de inteligencia antifraude.

El repositorio concentra el SQL analitico (KPIs, histogramas, series y
actividad auditable) sin cargar los casos completos en memoria. Los filtros se
construyen con parametros enlazados y las columnas de agrupacion se validan
contra una lista blanca.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from ..db.database import Database

_DIMENSIONS = frozenset(
    {
        "risk_level",
        "status",
        "result",
        "source",
        "evidence_source",
        "assigned_to",
        "assigned_to_name",
        "model_version",
        "image_format",
    }
)


@dataclass(frozen=True, slots=True)
class AnalyticsFilter:
    """Filtros compartidos por todos los agregados del tablero."""

    date_from: str | None = None
    date_to: str | None = None
    risk: str | None = None
    result: str | None = None
    status: str | None = None
    assigned_to: str | None = None
    without_dates: bool = False

    def shifted(self, start: str | None, end: str | None) -> AnalyticsFilter:
        """Copia del filtro con otra ventana temporal."""
        return AnalyticsFilter(
            date_from=start,
            date_to=end,
            risk=self.risk,
            result=self.result,
            status=self.status,
            assigned_to=self.assigned_to,
        )


class AnalyticsRepository:
    """Acceso SQL a indicadores operativos, de riesgo y de IA."""

    def __init__(self, database: Database) -> None:
        self._database = database

    # ------------------------------------------------------------- totales
    def totals(self, filters: AnalyticsFilter) -> dict[str, Any]:
        """Conteos, promedios y coberturas del conjunto filtrado."""
        where, params = _where(filters)
        with self._database.connect() as connection:
            row = connection.execute(
                f"""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                    SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                    SUM(CASE WHEN low_confidence = 1 THEN 1 ELSE 0 END) AS low_confidence,
                    SUM(CASE WHEN source = 'external' THEN 1 ELSE 0 END) AS external,
                    SUM(CASE WHEN heatmap_path IS NOT NULL THEN 1 ELSE 0 END) AS heatmaps,
                    SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical,
                    SUM(CASE WHEN risk_level = 'high' THEN 1 ELSE 0 END) AS high,
                    SUM(CASE WHEN risk_level = 'medium' THEN 1 ELSE 0 END) AS medium,
                    SUM(CASE WHEN risk_level = 'low' THEN 1 ELSE 0 END) AS low,
                    SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
                    SUM(CASE WHEN status = 'in_review' THEN 1 ELSE 0 END) AS in_review,
                    SUM(CASE WHEN status = 'escalated' THEN 1 ELSE 0 END) AS escalated,
                    SUM(CASE WHEN status = 'closed' THEN 1 ELSE 0 END) AS closed,
                    SUM(CASE WHEN status = 'definitive' THEN 1 ELSE 0 END) AS definitive,
                    SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END) AS returned,
                    SUM(CASE WHEN audit_validation = 'pending' THEN 1 ELSE 0 END)
                        AS pending_validation,
                    SUM(CASE WHEN audit_validation = 'rejected' THEN 1 ELSE 0 END)
                        AS rejected,
                    SUM(CASE WHEN status IN ('pending', 'in_review', 'escalated', 'returned')
                        THEN 1 ELSE 0 END) AS open_cases,
                    SUM(CASE WHEN assigned_to IS NOT NULL
                        AND status NOT IN ('closed', 'definitive') THEN 1 ELSE 0 END)
                        AS assigned,
                    SUM(CASE WHEN decision IS NOT NULL THEN 1 ELSE 0 END) AS labeled,
                    AVG(score) AS mean_score,
                    MIN(score) AS min_score,
                    MAX(score) AS max_score,
                    AVG(threshold) AS mean_threshold,
                    AVG(latency_ms) AS avg_latency_ms,
                    AVG(CASE WHEN closed_at IS NOT NULL
                        THEN (julianday(closed_at) - julianday(created_at)) * 86400.0
                        END) AS avg_close_seconds,
                    AVG(CASE WHEN assigned_at IS NOT NULL
                        THEN (julianday(assigned_at) - julianday(created_at)) * 86400.0
                        END) AS avg_assignment_seconds
                FROM cases{where}
                """,
                params,
            ).fetchone()
        return _counts(row)

    def today_and_month(self, filters: AnalyticsFilter) -> dict[str, int]:
        """Casos procesados hoy y en el mes calendario vigente.

        Se conservan los filtros de riesgo/resultado/estado, pero se ignoran las
        fechas del segmentador para que los KPI 'hoy' y 'mes' sean absolutos.
        """
        base = AnalyticsFilter(
            risk=filters.risk,
            result=filters.result,
            status=filters.status,
            assigned_to=filters.assigned_to,
        )
        stats = self.totals(base)
        today_where, today_params = _where(base)
        today_where = _append_clause(
            today_where, "substr(created_at, 1, 10) = date('now', 'localtime')"
        )
        month_where, month_params = _where(base)
        month_where = _append_clause(
            month_where,
            "substr(created_at, 1, 7) = strftime('%Y-%m', 'now', 'localtime')",
        )
        with self._database.connect() as connection:
            today = connection.execute(
                f"""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical
                  FROM cases{today_where}
                """,
                today_params,
            ).fetchone()
            month = connection.execute(
                f"""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical
                  FROM cases{month_where}
                """,
                month_params,
            ).fetchone()
        return {
            "today": int(today["total"] or 0) if today else 0,
            "today_fake": int(today["fake"] or 0) if today else 0,
            "today_critical": int(today["critical"] or 0) if today else 0,
            "month": int(month["total"] or 0) if month else 0,
            "month_fake": int(month["fake"] or 0) if month else 0,
            "month_critical": int(month["critical"] or 0) if month else 0,
            "all_time": int(stats.get("total") or 0),
        }

    # ------------------------------------------------------------- series
    def by_day(self, filters: AnalyticsFilter) -> list[dict[str, Any]]:
        where, params = _where(filters)
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT substr(created_at, 1, 10) AS day,
                       COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                       SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical,
                       SUM(CASE WHEN low_confidence = 1 THEN 1 ELSE 0 END) AS low_confidence,
                       AVG(score) AS mean_score,
                       AVG(latency_ms) AS avg_latency_ms
                  FROM cases{where}
                 GROUP BY day
                 ORDER BY day ASC
                """,
                params,
            ).fetchall()
        return _rows(rows)

    def by_period(self, filters: AnalyticsFilter, period: str) -> list[dict[str, Any]]:
        """Serie agregada por dia, semana, mes o trimestre."""
        expressions = {
            "day": "substr(created_at, 1, 10)",
            "week": "strftime('%Y-W%W', created_at)",
            "month": "substr(created_at, 1, 7)",
            "quarter": (
                "strftime('%Y', created_at) || '-Q' || "
                "((CAST(strftime('%m', created_at) AS INTEGER) + 2) / 3)"
            ),
        }
        expression = expressions.get(period)
        if expression is None:
            raise ValueError(f"periodo no soportado: {period}")
        where, params = _where(filters)
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT {expression} AS bucket,
                       COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                       SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical,
                       SUM(CASE WHEN low_confidence = 1 THEN 1 ELSE 0 END) AS low_confidence,
                       AVG(score) AS mean_score,
                       AVG(latency_ms) AS avg_latency_ms
                  FROM cases{where}
                 GROUP BY bucket
                 ORDER BY bucket ASC
                """,
                params,
            ).fetchall()
        return _rows(rows)

    def risk_matrix(self, filters: AnalyticsFilter) -> list[dict[str, Any]]:
        """Cruza nivel de riesgo con estado del flujo."""
        where, params = _where(filters)
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT risk_level, status, COUNT(*) AS total
                  FROM cases{where}
                 GROUP BY risk_level, status
                 ORDER BY risk_level, status
                """,
                params,
            ).fetchall()
        return _rows(rows)

    def count_cases(self, filters: AnalyticsFilter, extra: str) -> int:
        """Cuenta casos que cumplen un predicado adicional seguro."""
        where, params = _where(filters)
        where = _append_clause(where, extra)
        with self._database.connect() as connection:
            row = connection.execute(
                f"SELECT COUNT(*) AS total FROM cases{where}", params
            ).fetchone()
        return int(row["total"] or 0) if row else 0

    def calibration(self, filters: AnalyticsFilter, bins: int = 10) -> list[dict[str, Any]]:
        """Curva de calibracion usando la decision humana como referencia."""
        bins = max(4, min(20, bins))
        where, params = _where(filters)
        where = _append_clause(where, "decision IS NOT NULL")
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT MIN(CAST(score * ? AS INTEGER), ?) AS bin,
                       COUNT(*) AS total,
                       AVG(score) AS mean_score,
                       SUM(CASE WHEN decision = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN decision = 'real' THEN 1 ELSE 0 END) AS real
                  FROM cases{where}
                 GROUP BY bin
                 ORDER BY bin ASC
                """,
                [bins, bins - 1, *params],
            ).fetchall()
        return _rows(rows)

    def reviewers(self, filters: AnalyticsFilter) -> list[dict[str, Any]]:
        """Agregados por revisor que registro la decision humana.

        Permite medir si la referencia humana es consistente: acuerdo con el
        modelo, anulaciones, baja confianza y validacion posterior del auditor.
        """
        where, params = _where(filters)
        where = _append_clause(where, "decision IS NOT NULL AND decision_by IS NOT NULL")
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT decision_by AS email,
                       MAX(decision_by_name) AS name,
                       COUNT(*) AS labeled,
                       SUM(CASE WHEN decision = result THEN 1 ELSE 0 END) AS agreement,
                       SUM(CASE WHEN decision != result THEN 1 ELSE 0 END) AS overrides,
                       SUM(CASE WHEN decision = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS model_fake,
                       SUM(CASE WHEN low_confidence = 1 THEN 1 ELSE 0 END) AS low_confidence,
                       AVG(score) AS mean_score,
                       AVG(CASE WHEN decision != result THEN score END) AS mean_override_score,
                       SUM(CASE WHEN audit_validation = 'confirmed' THEN 1 ELSE 0 END) AS confirmed,
                       SUM(CASE WHEN audit_validation = 'rejected' THEN 1 ELSE 0 END) AS rejected,
                       SUM(CASE WHEN audit_validation = 'pending' THEN 1 ELSE 0 END) AS pending,
                       AVG(CASE WHEN decision_at IS NOT NULL
                           THEN (julianday(decision_at) - julianday(created_at)) * 86400.0
                           END) AS avg_decision_seconds
                  FROM cases{where}
                 GROUP BY decision_by
                 ORDER BY labeled DESC, email
                """,
                params,
            ).fetchall()
        return _rows(rows)

    def activity_heatmap(
        self, *, date_from: str | None = None, date_to: str | None = None
    ) -> list[dict[str, Any]]:
        """Actividad auditable por dia de la semana y hora del dia."""
        where, params = _audit_where(date_from, date_to)
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT CAST(strftime('%w', created_at) AS INTEGER) AS weekday,
                       CAST(substr(created_at, 12, 2) AS INTEGER) AS hour,
                       COUNT(*) AS total
                  FROM audit_events{where}
                 GROUP BY weekday, hour
                 ORDER BY weekday, hour
                """,
                params,
            ).fetchall()
        return _rows(rows)

    def by_dimension(self, filters: AnalyticsFilter, column: str) -> list[dict[str, Any]]:
        if column not in _DIMENSIONS:
            raise ValueError(f"dimension no soportada: {column}")
        where, params = _where(filters)
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT COALESCE({column}, 'sin_dato') AS key,
                       COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       SUM(CASE WHEN result = 'real' THEN 1 ELSE 0 END) AS real,
                       AVG(score) AS mean_score
                  FROM cases{where}
                 GROUP BY {column}
                 ORDER BY total DESC
                """,
                params,
            ).fetchall()
        return _rows(rows)

    def score_histogram(self, filters: AnalyticsFilter, bins: int = 20) -> dict[str, Any]:
        """Histograma fino del score con desglose Real/Fake."""
        where, params = _where(filters)
        bins = max(5, min(50, bins))
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT MIN(CAST(score * ? AS INTEGER), ?) AS bin,
                       COUNT(*) AS total,
                       SUM(CASE WHEN result = 'fake' THEN 1 ELSE 0 END) AS fake,
                       AVG(threshold) AS mean_threshold
                  FROM cases{where}
                 GROUP BY bin
                 ORDER BY bin ASC
                """,
                [bins, bins - 1, *params],
            ).fetchall()
        data = [
            {key: row[key] for key in row.keys()}  # noqa: SIM118 - sqlite3.Row
            for row in rows
        ]
        indexed = {int(row["bin"]): row for row in data}
        threshold = next(
            (float(row["mean_threshold"]) for row in data if row["mean_threshold"] is not None),
            0.5,
        )
        counts = [int(indexed.get(index, {}).get("total") or 0) for index in range(bins)]
        fake = [int(indexed.get(index, {}).get("fake") or 0) for index in range(bins)]
        labels = [f"{index / bins:.2f}" for index in range(bins)]
        return {
            "bins": bins,
            "labels": labels,
            "counts": counts,
            "fake": fake,
            "real": [counts[index] - fake[index] for index in range(bins)],
            "threshold": round(threshold, 4),
        }

    def scores_between(self, start: str, end: str) -> list[float]:
        """Scores de casos creados en la ventana ``[start, end)`` (ISO UTC)."""
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT score FROM cases
                 WHERE score IS NOT NULL AND created_at >= ? AND created_at < ?
                 ORDER BY created_at ASC
                """,
                (start, end),
            ).fetchall()
        return [float(row["score"]) for row in rows]

    # -------------------------------------------------------------- casos
    def case_ids(
        self,
        filters: AnalyticsFilter,
        *,
        extra: str | None = None,
        order: str = "created_at DESC",
        limit: int = 8,
    ) -> list[str]:
        """Identificadores ordenados para listas de atencion."""
        where, params = _where(filters)
        if extra:
            where = _append_clause(where, extra)
        safe_order = _safe_order(order)
        with self._database.connect() as connection:
            rows = connection.execute(
                f"SELECT id FROM cases{where} ORDER BY {safe_order} LIMIT ?",
                [*params, max(1, min(limit, 200))],
            ).fetchall()
        return [str(row["id"]) for row in rows]

    def heatmap_coverage(self, filters: AnalyticsFilter) -> dict[str, Any]:
        where, params = _where(filters)
        with self._database.connect() as connection:
            row = connection.execute(
                f"""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN heatmap_path IS NOT NULL THEN 1 ELSE 0 END) AS with_heatmap,
                       SUM(CASE WHEN original_path IS NOT NULL THEN 1 ELSE 0 END) AS with_image
                  FROM cases{where}
                """,
                params,
            ).fetchone()
        total = int(row["total"] or 0) if row else 0
        heatmaps = int(row["with_heatmap"] or 0) if row else 0
        images = int(row["with_image"] or 0) if row else 0
        return {
            "total": total,
            "with_heatmap": heatmaps,
            "with_image": images,
            "heatmap_rate": round(heatmaps / total, 4) if total else 0.0,
            "image_rate": round(images / total, 4) if total else 0.0,
        }

    def labels(self, filters: AnalyticsFilter) -> list[dict[str, Any]]:
        """Pares modelo/clasificacion humana para metricas supervisadas."""
        where, params = _where(filters)
        where = _append_clause(where, "decision IS NOT NULL")
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT result, decision, score, threshold, low_confidence, source
                  FROM cases{where}
                """,
                params,
            ).fetchall()
        return _rows(rows)

    # ------------------------------------------------------------ auditoría
    def audit_summary(
        self, *, date_from: str | None = None, date_to: str | None = None
    ) -> dict[str, Any]:
        where, params = _audit_where(date_from, date_to)
        with self._database.connect() as connection:
            total_row = connection.execute(
                f"SELECT COUNT(*) AS total FROM audit_events{where}", params
            ).fetchone()
            by_action = connection.execute(
                f"""
                SELECT action, action_label, COUNT(*) AS total
                  FROM audit_events{where}
                 GROUP BY action, action_label
                 ORDER BY total DESC
                """,
                params,
            ).fetchall()
            by_actor = connection.execute(
                f"""
                SELECT actor, actor_name, COUNT(*) AS total
                  FROM audit_events{where}
                 GROUP BY actor, actor_name
                 ORDER BY total DESC
                 LIMIT 12
                """,
                params,
            ).fetchall()
            by_day = connection.execute(
                f"""
                SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS total
                  FROM audit_events{where}
                 GROUP BY day
                 ORDER BY day ASC
                """,
                params,
            ).fetchall()
            by_hour = connection.execute(
                f"""
                SELECT CAST(substr(created_at, 12, 2) AS INTEGER) AS hour,
                       COUNT(*) AS total
                  FROM audit_events{where}
                 GROUP BY hour
                 ORDER BY hour ASC
                """,
                params,
            ).fetchall()
            recent = connection.execute(
                f"""
                SELECT * FROM audit_events{where}
                 ORDER BY created_at DESC, id DESC
                 LIMIT 20
                """,
                params,
            ).fetchall()
        return {
            "total": int(total_row["total"] or 0) if total_row else 0,
            "by_action": _rows(by_action),
            "by_actor": _rows(by_actor),
            "by_day": _rows(by_day),
            "by_hour": _rows(by_hour),
            "recent": [_audit_row(row) for row in recent],
        }

    def reassignments(self, limit: int = 200) -> list[dict[str, Any]]:
        """Eventos de asignación con origen distinto de nulo (reasignaciones)."""
        with self._database.connect() as connection:
            rows = connection.execute(
                """
                SELECT case_id, actor_name, created_at, detail_json
                  FROM audit_events
                 WHERE action = 'case.assigned'
                 ORDER BY created_at DESC, id DESC
                 LIMIT ?
                """,
                (max(1, min(limit, 1000)),),
            ).fetchall()
        grouped: dict[str, dict[str, Any]] = {}
        for row in rows:
            detail = _load_json(row["detail_json"])
            origin = detail.get("from")
            if not origin or not row["case_id"]:
                continue
            item = grouped.setdefault(
                str(row["case_id"]),
                {
                    "case_id": str(row["case_id"]),
                    "changes": 0,
                    "last_at": str(row["created_at"]),
                    "last_from": origin,
                    "last_to": detail.get("to"),
                    "actor_name": str(row["actor_name"]),
                },
            )
            item["changes"] += 1
        return sorted(
            grouped.values(), key=lambda item: (item["changes"], item["last_at"]), reverse=True
        )


def _where(filters: AnalyticsFilter) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if filters.date_from and not filters.without_dates:
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(filters.date_from)
    if filters.date_to and not filters.without_dates:
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(filters.date_to)
    if filters.risk:
        clauses.append("risk_level = ?")
        params.append(filters.risk)
    if filters.result:
        clauses.append("result = ?")
        params.append(filters.result)
    if filters.status:
        clauses.append("status = ?")
        params.append(filters.status)
    if filters.assigned_to:
        clauses.append("assigned_to = ?")
        params.append(filters.assigned_to.strip().lower())
    if not clauses:
        return "", params
    return " WHERE " + " AND ".join(clauses), params


def _audit_where(date_from: str | None, date_to: str | None) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if date_from:
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(date_to)
    if not clauses:
        return "", params
    return " WHERE " + " AND ".join(clauses), params


def _append_clause(where: str, clause: str) -> str:
    return f"{where} AND {clause}" if where else f" WHERE {clause}"


def _safe_order(order: str) -> str:
    allowed = {
        "created_at DESC",
        "created_at ASC",
        "score DESC",
        "score ASC",
        "ABS(score - threshold) ASC",
        "ABS(score - 0.5) ASC",
        "risk_level ASC",
        "updated_at DESC",
    }
    return order if order in allowed else "created_at DESC"


def _rows(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [
        {key: row[key] for key in row.keys()}  # noqa: SIM118 - sqlite3.Row
        for row in rows
    ]


def _counts(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {}
    return {key: row[key] for key in row.keys()}  # noqa: SIM118 - fila sqlite3


def _load_json(value: object) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(str(value))
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _audit_row(row: sqlite3.Row) -> dict[str, Any]:
    detail = _load_json(row["detail_json"])
    return {
        "id": int(row["id"]),
        "created_at": str(row["created_at"]),
        "action": str(row["action"]),
        "action_label": str(row["action_label"]),
        "actor": str(row["actor"]),
        "actor_name": str(row["actor_name"]),
        "case_id": str(row["case_id"]) if row["case_id"] else None,
        "result": str(row["result"]),
        "description": str(row["description"]),
        "detail": detail,
        "ip_address": str(row["ip_address"]) if row["ip_address"] else None,
        "user_agent": str(row["user_agent"]) if row["user_agent"] else None,
    }
