"""Tablero ejecutivo."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ...container import Container
from ...domain.errors import ValidationError
from ...domain.models import User
from ...domain.permissions import DASHBOARD_READ
from ..deps import get_container, require
from ..schemas import DashboardResponse

router = APIRouter(prefix="/dashboard", tags=["Tablero"])


@router.get(
    "",
    response_model=DashboardResponse,
    summary="Indicadores y series del tablero",
)
def dashboard(
    days: Annotated[int | None, Query(ge=1, le=3650, description="Ventana en dias")] = None,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> DashboardResponse:
    if date_from and date_to and date_from > date_to:
        raise ValidationError("date_from no puede ser posterior a date_to")
    return DashboardResponse(
        **container.dashboard.snapshot(days=days, date_from=date_from, date_to=date_to)
    )
