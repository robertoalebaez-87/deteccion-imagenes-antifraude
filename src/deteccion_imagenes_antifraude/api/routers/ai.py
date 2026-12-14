"""Capacidades de IA: estado del proveedor y ejecucion sin autoridad de decision."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...container import Container
from ...domain.ai import AiContext
from ...domain.models import User
from ...domain.permissions import CASES_READ
from ..deps import get_container, require
from ..schemas import AiCapabilitiesResponse, AiResultResponse, AiRunRequest

router = APIRouter(prefix="/ai", tags=["IA"])


@router.get(
    "/capabilities",
    response_model=AiCapabilitiesResponse,
    summary="Capacidades de IA disponibles",
)
def ai_capabilities(
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> AiCapabilitiesResponse:
    """Proveedor activo y estado de cada capacidad (incluidas las no disponibles)."""
    return AiCapabilitiesResponse(**container.ai.capabilities())


@router.post(
    "/run",
    response_model=AiResultResponse,
    summary="Ejecuta una capacidad de IA",
)
def ai_run(
    payload: AiRunRequest,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> AiResultResponse:
    """Ejecuta una capacidad registrada; la IA solo explica o sugiere."""
    context = AiContext(
        capability=payload.capability,
        question=payload.question,
        case_id=payload.case_id,
        screen=payload.screen,
    )
    return AiResultResponse(**container.ai.run(payload.capability, context).as_dict())
