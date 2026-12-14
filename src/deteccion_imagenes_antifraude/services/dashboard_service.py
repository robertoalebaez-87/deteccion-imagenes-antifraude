"""Metricas y series del tablero operativo."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from ..domain.clock import to_iso, utc_now
from ..domain.enums import RiskLevel
from ..domain.sla import SlaTargets, evaluate_sla, targets_from
from ..repositories.case_repository import CaseQuery, CaseRepository
from ..settings import Settings

_RISK_LEVELS = ("critical", "high", "medium", "low")
_STATUSES = ("pending", "in_review", "escalated", "closed", "definitive", "returned")


class DashboardService:
    """Agrega casos en indicadores, SLA y series listas para graficar."""

    def __init__(self, repository: CaseRepository, settings: Settings) -> None:
        self._repository = repository
        self._settings = settings

    def snapshot(
        self,
        *,
        days: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        today = datetime.now(UTC).date()
        start = date_from
        end = date_to or today.isoformat()
        if days is not None and start is None:
            start = (today - timedelta(days=max(1, days) - 1)).isoformat()
        query = CaseQuery(
            date_from=start,
            date_to=end if (start or date_to) else None,
            page_size=1,
        )
        aggregates = self._repository.aggregates(query)
        totals = aggregates["totals"]
        total = int(totals.get("total") or 0)
        fake = int(totals.get("fake") or 0)
        real = int(totals.get("real") or 0)
        critical = int(totals.get("critical") or 0)
        resolved = int(totals.get("definitive") or 0)

        cases = self._repository.iter_all(query)
        sla = self._sla(cases)
        by_responsible = self._by_responsible(cases)
        assigned = sum(1 for case in cases if case.assigned_to and not case.status.is_closed)
        closed_cases = sum(1 for case in cases if case.status.is_closed)

        daily = _fill_days(aggregates["by_day"], start, end, today)
        monthly = _monthly_series(aggregates["by_month"])
        bins = [int(aggregates["score_bins"].get(index, 0)) for index in range(10)]
        comparison = self._comparison(
            start,
            end,
            {
                "total": total,
                "fake": fake,
                "critical": critical,
                "open_cases": int(totals.get("open_cases") or 0),
                "pending_validation": int(totals.get("pending_validation") or 0),
                "definitive": int(totals.get("definitive") or 0),
                "avg_score": _round(totals.get("mean_score")),
            },
        )

        return {
            "generated_at": to_iso(utc_now()),
            "range": {"date_from": start, "date_to": end, "days": days},
            "kpis": {
                "total": total,
                "assigned": assigned,
                "pending": int(totals.get("open_cases") or 0),
                "closed_cases": closed_cases,
                "fake": fake,
                "real": real,
                "critical": critical,
                "high": int(totals.get("high") or 0),
                "medium": int(totals.get("medium") or 0),
                "low": int(totals.get("low") or 0),
                "low_confidence": int(totals.get("low_confidence") or 0),
                "external": int(totals.get("external") or 0),
                "open_cases": int(totals.get("open_cases") or 0),
                "resolved": resolved,
                "definitive": int(totals.get("definitive") or 0),
                "pending_validation": int(totals.get("pending_validation") or 0),
                "returned": int(totals.get("returned") or 0),
                "avg_score": _round(totals.get("mean_score")),
                "avg_latency_ms": _round(totals.get("avg_latency_ms")),
                "avg_close_seconds": _round(totals.get("avg_close_seconds")),
                "fake_rate": _rate(fake, total),
                "critical_rate": _rate(critical, total),
                "resolution_rate": _rate(resolved, total),
                "sla_compliance_rate": sla["compliance_rate"],
                "sla_overdue": sla["open"]["overdue"],
            },
            "risk_distribution": {level: int(totals.get(level) or 0) for level in _RISK_LEVELS},
            "status_distribution": {status: int(totals.get(status) or 0) for status in _STATUSES},
            "label_distribution": {"fake": fake, "real": real},
            "score_bins": bins,
            "score_bin_labels": [
                f"{index / 10:.1f}\u2013{(index + 1) / 10:.1f}" for index in range(10)
            ],
            "daily": daily,
            "monthly": monthly,
            "sla": sla,
            "comparison": comparison,
            "by_responsible": by_responsible,
            "recent_cases": [case.as_summary() for case in self._repository.recent(8)],
        }

    # ------------------------------------------------------------ internos
    def _targets(self) -> SlaTargets:
        return targets_from(
            assignment_minutes=self._settings.sla_assignment_minutes,
            review_hours=self._settings.sla_review_hours,
            close_hours=self._settings.sla_close_hours,
        )

    def _sla(self, cases: list[Any]) -> dict[str, Any]:
        """Tiempos promedio y semaforo de los casos abiertos."""
        now = utc_now()
        targets = self._targets()
        items = [
            evaluate_sla(
                created_at=case.created_at,
                assigned_at=case.assigned_at,
                closed_at=case.closed_at,
                now=now,
                targets=targets,
            )
            for case in cases
        ]
        open_items = [
            item for case, item in zip(cases, items, strict=True) if not case.status.is_closed
        ]
        closed_items = [
            item for case, item in zip(cases, items, strict=True) if case.status.is_closed
        ]
        open_counts = {"ok": 0, "warning": 0, "overdue": 0}
        for item in open_items:
            open_counts[str(item["state"])] += 1
        closed_ok = sum(1 for item in closed_items if item["state"] == "ok")
        return {
            "targets": {
                "assignment_minutes": self._settings.sla_assignment_minutes,
                "review_hours": self._settings.sla_review_hours,
                "close_hours": self._settings.sla_close_hours,
            },
            "averages": {
                "assignment_seconds": _mean([item["assignment_seconds"] for item in items]),
                "review_seconds": _mean([item["review_seconds"] for item in closed_items]),
                "close_seconds": _mean([item["close_seconds"] for item in closed_items]),
            },
            "open": open_counts,
            "closed": {
                "ok": closed_ok,
                "warning": sum(1 for item in closed_items if item["state"] == "warning"),
                "overdue": sum(1 for item in closed_items if item["state"] == "overdue"),
            },
            "compliance_rate": _rate(closed_ok, len(closed_items)),
        }

    def _comparison(
        self,
        start: str | None,
        end: str | None,
        current: dict[str, Any],
    ) -> dict[str, Any]:
        """Variación frente al periodo anterior de igual duración.

        Sin ventana temporal explícita no hay comparación posible: se declara
        en lugar de comparar contra un periodo inventado.
        """
        first = _parse_day(start) if start else None
        last = _parse_day(end) if end else None
        if first is None or last is None or last < first:
            return {"available": False, "reason": "sin ventana temporal comparable"}
        span = (last - first).days + 1
        previous_end = first - timedelta(days=1)
        previous_start = previous_end - timedelta(days=span - 1)
        totals = self._repository.aggregates(
            CaseQuery(
                date_from=previous_start.isoformat(),
                date_to=previous_end.isoformat(),
                page_size=1,
            )
        )["totals"]
        previous = {
            "total": int(totals.get("total") or 0),
            "fake": int(totals.get("fake") or 0),
            "critical": int(totals.get("critical") or 0),
            "open_cases": int(totals.get("open_cases") or 0),
            "pending_validation": int(totals.get("pending_validation") or 0),
            "definitive": int(totals.get("definitive") or 0),
            "avg_score": _round(totals.get("mean_score")),
        }
        return {
            "available": True,
            "period": {"date_from": first.isoformat(), "date_to": last.isoformat(), "days": span},
            "previous_period": {
                "date_from": previous_start.isoformat(),
                "date_to": previous_end.isoformat(),
                "days": span,
            },
            "previous": previous,
            "deltas": {key: _delta(current.get(key), previous.get(key)) for key in previous},
        }

    @staticmethod
    def _by_responsible(cases: list[Any]) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for case in cases:
            if not case.assigned_to:
                continue
            item = grouped.setdefault(
                case.assigned_to,
                {
                    "email": case.assigned_to,
                    "full_name": case.assigned_to_name or case.assigned_to,
                    "total": 0,
                    "active": 0,
                    "resolved": 0,
                    "critical": 0,
                    "_close_seconds": [],
                },
            )
            item["total"] += 1
            if not case.status.is_closed:
                item["active"] += 1
            if case.status.is_definitive:
                item["resolved"] += 1
            if not case.status.is_closed and case.risk_level is RiskLevel.CRITICAL:
                item["critical"] += 1
            if case.closed_at:
                item["_close_seconds"].append(
                    max(0.0, (case.closed_at - case.created_at).total_seconds())
                )
        rows: list[dict[str, Any]] = []
        for item in grouped.values():
            closes = item.pop("_close_seconds")
            item["resolution_rate"] = _rate(item["resolved"], item["total"])
            item["avg_close_seconds"] = _mean(closes)
            rows.append(item)
        rows.sort(key=lambda row: (-row["active"], -row["total"], row["full_name"].lower()))
        return rows


def _fill_days(
    rows: list[dict[str, Any]],
    start: str | None,
    end: str | None,
    today: date,
) -> list[dict[str, Any]]:
    indexed = {str(row["day"]): row for row in rows}
    if start:
        first = _parse_day(start) or today
    elif rows:
        first = _parse_day(str(rows[0]["day"])) or today
    else:
        first = today
    last = _parse_day(end) if end else (_parse_day(str(rows[-1]["day"])) if rows else today)
    last = last or today
    if last < first:
        first, last = last, first
    span = (last - first).days
    if span > 400:  # limita el payload de la serie diaria
        first = last - timedelta(days=400)
    series: list[dict[str, Any]] = []
    cursor = first
    while cursor <= last:
        key = cursor.isoformat()
        row = indexed.get(key, {})
        series.append(
            {
                "date": key,
                "total": int(row.get("total") or 0),
                "fake": int(row.get("fake") or 0),
                "real": int(row.get("real") or 0),
                "critical": int(row.get("critical") or 0),
            }
        )
        cursor += timedelta(days=1)
    return series


def _monthly_series(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cumulative = 0
    series: list[dict[str, Any]] = []
    for row in rows:
        month = str(row["month"])
        total = int(row.get("total") or 0)
        cumulative += total
        series.append(
            {
                "month": month,
                "label": _month_label(month),
                "total": total,
                "fake": int(row.get("fake") or 0),
                "real": int(row.get("real") or 0),
                "mean_score": _round(row.get("mean_score")),
                "cumulative": cumulative,
            }
        )
    return series


def _month_label(value: str) -> str:
    try:
        parsed = datetime.strptime(value, "%Y-%m")
    except ValueError:
        return value
    months = (
        "ene",
        "feb",
        "mar",
        "abr",
        "may",
        "jun",
        "jul",
        "ago",
        "sep",
        "oct",
        "nov",
        "dic",
    )
    return f"{months[parsed.month - 1]} {parsed.year}"


def _parse_day(value: str) -> date | None:
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _rate(part: int, total: int) -> float:
    return round(part / total, 4) if total else 0.0


def _round(value: Any) -> float | None:
    return round(float(value), 4) if value is not None else None


def _mean(values: list[float | None]) -> float | None:
    clean = [float(value) for value in values if value is not None]
    return round(sum(clean) / len(clean), 1) if clean else None


def _delta(current: Any, previous: Any) -> dict[str, Any]:
    """Diferencia absoluta y relativa; sin base no se inventa un porcentaje."""
    if current is None or previous is None:
        return {"current": current, "previous": previous, "delta": None, "rate": None}
    difference = round(float(current) - float(previous), 4)
    base = float(previous)
    return {
        "current": current,
        "previous": previous,
        "delta": difference,
        "rate": round(difference / base, 4) if base else None,
    }
