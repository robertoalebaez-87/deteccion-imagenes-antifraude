"""Capacidades de IA: estado del proveedor y ejecucion sin autoridad de decision."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ...container import Container
from ...domain.ai import AiContext
from ...domain.models import User
from ...domain.permissions import ANALYSIS_RUN, CASES_READ
from ..deps import get_container, require
from ..schemas import (
    AiCapabilitiesResponse,
    AiResultResponse,
    AiRunRequest,
    SemanticIndexResponse,
    SemanticSearchResponse,
)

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


@router.get(
    "/search",
    response_model=SemanticSearchResponse,
    summary="Busqueda semantica de casos",
)
def semantic_search(
    q: Annotated[
        str, Query(min_length=1, max_length=500, description="Consulta en lenguaje natural")
    ],
    limit: Annotated[int, Query(ge=1, le=25)] = 8,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> SemanticSearchResponse:
    """Casos parecidos por significado; declara si no hay proveedor o índice."""
    return SemanticSearchResponse(**container.semantic.search(q, limit=limit))


@router.post(
    "/index",
    response_model=SemanticIndexResponse,
    summary="Indexa casos para busqueda semantica",
)
def semantic_index(
    _: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> SemanticIndexResponse:
    """Reindexación incremental: solo recalcula documentos que cambiaron."""
    return SemanticIndexResponse(**container.semantic.index())
