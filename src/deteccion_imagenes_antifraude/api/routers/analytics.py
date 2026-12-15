"""Endpoints de inteligencia analitica y reportes ejecutivos."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from ...container import Container
from ...domain.enums import AuditAction
from ...domain.models import User
from ...domain.permissions import AUDIT_READ, DASHBOARD_READ, EXPORT_RUN
from ...repositories.analytics_repository import AnalyticsFilter
from ...services.analytics_export_service import filename
from ..deps import get_container, require
from ..schemas import (
    AnalyticsAuditResponse,
    AnalyticsDriftResponse,
    AnalyticsModelResponse,
    AnalyticsOverviewResponse,
    AnalyticsRiskResponse,
    AnalyticsTrendsResponse,
)

router = APIRouter(prefix="/analytics", tags=["Inteligencia"])


def analytics_filters(
    days: Annotated[int | None, Query(ge=1, le=3650, description="Ventana en dias")] = None,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    risk: Annotated[Literal["low", "medium", "high", "critical"] | None, Query()] = None,
    result: Annotated[Literal["real", "fake"] | None, Query()] = None,
    status: Annotated[
        Literal["pending", "in_review", "escalated", "closed", "definitive", "returned"] | None,
        Query(),
    ] = None,
    assigned_to: Annotated[str | None, Query(max_length=254)] = None,
    container: Container = Depends(get_container),
) -> AnalyticsFilter:
    """Segmentadores compartidos por los tableros de inteligencia."""
    return container.analytics.filters(
        days=days,
        date_from=date_from,
        date_to=date_to,
        risk=risk,
        result=result,
        status=status,
        assigned_to=assigned_to,
    )


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="KPIs y distribuciones del tablero",
)
def overview(
    filters: AnalyticsFilter = Depends(analytics_filters),
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> AnalyticsOverviewResponse:
    return AnalyticsOverviewResponse(**container.analytics.overview(filters))


@router.get(
    "/trends",
    response_model=AnalyticsTrendsResponse,
    summary="Series temporales, comparacion y pronostico",
)
def trends(
    period: Annotated[
        Literal["day", "week", "month", "quarter"], Query(description="Granularidad")
    ] = "day",
    filters: AnalyticsFilter = Depends(analytics_filters),
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> AnalyticsTrendsResponse:
    return AnalyticsTrendsResponse(**container.analytics.trends(filters, period))


@router.get(
    "/risk",
    response_model=AnalyticsRiskResponse,
    summary="Riesgo, incertidumbre y colas de trabajo",
)
def risk(
    filters: AnalyticsFilter = Depends(analytics_filters),
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> AnalyticsRiskResponse:
    return AnalyticsRiskResponse(**container.analytics.risk(filters))


@router.get(
    "/model",
    response_model=AnalyticsModelResponse,
    summary="Matriz de confusion y calibracion del modelo",
    description=(
        "Las metricas usan la clasificacion humana registrada como referencia. "
        "Un caso sin decision no entra en la matriz de confusion."
    ),
)
def model(
    filters: AnalyticsFilter = Depends(analytics_filters),
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> AnalyticsModelResponse:
    return AnalyticsModelResponse(**container.analytics.model(filters))


@router.get(
    "/drift",
    response_model=AnalyticsDriftResponse,
    summary="Deriva de la distribucion del score",
    description=(
        "Compara la distribucion del score del periodo con la del periodo anterior "
        "de igual duracion (PSI y KS). Con menos de 10 casos por periodo no calcula."
    ),
)
def drift(
    filters: AnalyticsFilter = Depends(analytics_filters),
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> AnalyticsDriftResponse:
    return AnalyticsDriftResponse(**container.analytics.drift(filters))


@router.get(
    "/audit",
    response_model=AnalyticsAuditResponse,
    summary="Actividad del historial auditable",
)
def audit_activity(
    days: Annotated[int | None, Query(ge=1, le=3650)] = 30,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    _: User = Depends(require(AUDIT_READ)),
    container: Container = Depends(get_container),
) -> AnalyticsAuditResponse:
    return AnalyticsAuditResponse(
        **container.analytics.audit(days=days, date_from=date_from, date_to=date_to)
    )


@router.get(
    "/export/{fmt}",
    summary="Exportar reporte ejecutivo (csv, xlsx o pdf)",
    response_class=Response,
)
def export_report(
    fmt: Literal["csv", "xlsx", "pdf"],
    filters: AnalyticsFilter = Depends(analytics_filters),
    user: User = Depends(require(EXPORT_RUN)),
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> Response:
    rows = container.analytics.export_rows(filters)
    overview = container.analytics.overview(filters)
    risk = container.analytics.risk(filters)
    model = container.analytics.model(filters)
    if fmt == "csv":
        payload = container.analytics_export.export_csv(rows)
        media = "text/csv; charset=utf-8"
    elif fmt == "xlsx":
        payload = container.analytics_export.export_xlsx(
            overview=overview,
            risk=risk,
            model=model,
            rows=rows,
            generated_by=user.full_name,
        )
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        payload = container.analytics_export.export_pdf(
            overview=overview,
            risk=risk,
            model=model,
            rows=rows,
            generated_by=user.full_name,
        )
        media = "application/pdf"
    container.audit.record(
        AuditAction.REPORT_GENERATED,
        actor=user,
        result="ok",
        description=f"Reporte ejecutivo {fmt.upper()} de {len(rows)} casos",
        detail={
            "format": fmt,
            "rows": len(rows),
            "date_from": filters.date_from,
            "date_to": filters.date_to,
        },
    )
    return Response(
        content=payload,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename(fmt)}"'},
    )
