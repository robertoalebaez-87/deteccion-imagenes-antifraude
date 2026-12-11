"""Metricas y series del tablero ejecutivo."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from ..domain.clock import to_iso, utc_now
from ..repositories.case_repository import CaseQuery, CaseRepository

_RISK_LEVELS = ("critical", "high", "medium", "low")
_STATUSES = ("pending", "in_review", "escalated", "closed", "definitive", "returned")


class DashboardService:
    """Agrega casos en indicadores y series listas para graficar."""

    def __init__(self, repository: CaseRepository) -> None:
        self._repository = repository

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

        daily = _fill_days(aggregates["by_day"], start, end, today)
        monthly = _monthly_series(aggregates["by_month"])
        bins = [int(aggregates["score_bins"].get(index, 0)) for index in range(10)]

        return {
            "generated_at": to_iso(utc_now()),
            "range": {"date_from": start, "date_to": end, "days": days},
            "kpis": {
                "total": total,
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
            "recent_cases": [case.as_summary() for case in self._repository.recent(8)],
        }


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
