"""Consulta del historial auditable global."""

from __future__ import annotations

import io
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from ...container import Container
from ...domain.models import User
from ...domain.permissions import AUDIT_READ
from ...repositories.audit_repository import AuditQuery
from ..deps import get_container, require
from ..schemas import AuditEventResponse, AuditListResponse

router = APIRouter(prefix="/audit", tags=["Auditoría"])


@router.get(
    "",
    response_model=AuditListResponse,
    summary="Listar eventos auditables",
)
def list_audit(
    case_id: Annotated[str | None, Query(max_length=120)] = None,
    action: Annotated[str | None, Query(max_length=80)] = None,
    actor: Annotated[str | None, Query(max_length=254)] = None,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    _: User = Depends(require(AUDIT_READ)),
    container: Container = Depends(get_container),
) -> AuditListResponse:
    events, total = container.audit.list(
        AuditQuery(
            case_id=case_id,
            action=action,
            actor=actor,
            date_from=date_from,
            date_to=date_to,
            search=q,
            page=page,
            page_size=page_size,
        )
    )
    return AuditListResponse(
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
        items=[AuditEventResponse(**event.as_dict()) for event in events],
    )


@router.get(
    "/siem",
    response_class=StreamingResponse,
    summary="Exportar eventos para SIEM (NDJSON incremental)",
)
def siem_export(
    since_id: Annotated[int, Query(ge=0, description="Ultimo id ya procesado")] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    _: User = Depends(require(AUDIT_READ)),
    container: Container = Depends(get_container),
) -> StreamingResponse:
    events = container.audit.stream_since(since_id, limit)
    body = "".join(json.dumps(event.as_dict(), ensure_ascii=False) + "\n" for event in events)
    return StreamingResponse(
        io.BytesIO(body.encode("utf-8")),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/actions",
    response_model=list[dict[str, str]],
    summary="Acciones auditables disponibles",
)
def list_actions(
    _: User = Depends(require(AUDIT_READ)),
    container: Container = Depends(get_container),
) -> list[dict[str, str]]:
    return [{"action": action, "label": label} for action, label in container.audit.actions()]
