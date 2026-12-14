"""Alertas operativas derivadas de reglas sobre los casos."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...container import Container
from ...domain.models import User
from ...domain.permissions import CASES_READ
from ..deps import get_container, require
from ..schemas import AlertsResponse

router = APIRouter(tags=["Sistema"])


@router.get(
    "/alerts",
    response_model=AlertsResponse,
    summary="Alertas operativas vigentes",
)
def alerts(
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> AlertsResponse:
    """SLA, validaciones pendientes, duplicados, retención y baja confianza."""
    return AlertsResponse(**container.alerts.summary())
