"""Sugerencias ortograficas para observaciones y notas."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...container import Container
from ..deps import CurrentUser, get_container
from ..schemas import (
    SpellingCheckRequest,
    SpellingCheckResponse,
    SpellingSuggestionResponse,
)

router = APIRouter(prefix="/spelling", tags=["Ortografía"])


@router.post(
    "/check",
    response_model=SpellingCheckResponse,
    summary="Sugerencias ortograficas para un texto",
    description=(
        "Devuelve palabras dudosas con reemplazos propuestos. No modifica el "
        "texto: la decision de aplicar la sugerencia es del analista."
    ),
)
def check(
    payload: SpellingCheckRequest,
    _: CurrentUser,
    container: Container = Depends(get_container),
) -> SpellingCheckResponse:
    items = container.spelling.check(payload.text)
    return SpellingCheckResponse(
        suggestions=[SpellingSuggestionResponse(**item.as_dict()) for item in items]
    )
