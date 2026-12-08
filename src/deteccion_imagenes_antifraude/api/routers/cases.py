"""Endpoints de casos, evidencia, notas y exportacion."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse

from ...container import Container
from ...domain.enums import AuditAction
from ...domain.errors import NotFoundError, ValidationError
from ...domain.models import Case, User
from ...domain.permissions import (
    CASES_ASSIGN,
    CASES_CHANGE_RISK,
    CASES_COMMENT,
    CASES_READ,
    CASES_TRANSITION,
    EXPORT_RUN,
    REPORTS_GENERATE,
)
from ...repositories.case_repository import CaseQuery
from ..deps import client_meta, get_container, require
from ..schemas import (
    AssignRequest,
    AuditEventResponse,
    CaseDetail,
    CaseListResponse,
    CaseNoteResponse,
    CaseSummary,
    NoteCreateRequest,
    RiskChangeRequest,
    StatusChangeRequest,
)

router = APIRouter(prefix="/cases", tags=["Casos"])

_IMAGE_TYPES = {
    "jpeg": "image/jpeg",
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def _query(
    *,
    status: str | None,
    risk: str | None,
    result: str | None,
    date_from: str | None,
    date_to: str | None,
    q: str | None,
    assigned_to: str | None,
    min_score: float | None,
    max_score: float | None,
    sort: str,
    page: int,
    page_size: int,
) -> CaseQuery:
    return CaseQuery(
        status=status,
        risk=risk,
        result=result,
        date_from=date_from,
        date_to=date_to,
        search=q,
        assigned_to=assigned_to,
        min_score=min_score,
        max_score=max_score,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get(
    "",
    response_model=CaseListResponse,
    summary="Listar casos con filtros",
)
def list_cases(
    status: Annotated[
        Literal["pending", "in_review", "audit", "escalated", "confirmed_fraud", "discarded"]
        | None,
        Query(description="Estado del caso"),
    ] = None,
    risk: Annotated[
        Literal["low", "medium", "high", "critical"] | None,
        Query(description="Nivel de riesgo"),
    ] = None,
    result: Annotated[Literal["real", "fake"] | None, Query()] = None,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    assigned_to: Annotated[str | None, Query(max_length=254)] = None,
    min_score: Annotated[float | None, Query(ge=0, le=1)] = None,
    max_score: Annotated[float | None, Query(ge=0, le=1)] = None,
    sort: Annotated[
        Literal["newest", "oldest", "score_desc", "score_asc", "risk", "updated"],
        Query(),
    ] = "newest",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> CaseListResponse:
    if min_score is not None and max_score is not None and min_score > max_score:
        raise ValidationError("min_score no puede ser mayor que max_score")
    query = _query(
        status=status,
        risk=risk,
        result=result,
        date_from=date_from,
        date_to=date_to,
        q=q,
        assigned_to=assigned_to,
        min_score=min_score,
        max_score=max_score,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    items, total = container.cases.list(query)
    return CaseListResponse(
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
        items=[CaseSummary(**case.as_summary()) for case in items],
    )


@router.get(
    "/export",
    summary="Exportar casos filtrados en CSV",
    response_class=Response,
)
def export_cases(
    status: Annotated[str | None, Query()] = None,
    risk: Annotated[str | None, Query()] = None,
    result: Annotated[str | None, Query()] = None,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    assigned_to: Annotated[str | None, Query(max_length=254)] = None,
    sort: Annotated[str, Query()] = "newest",
    user: User = Depends(require(EXPORT_RUN)),
    container: Container = Depends(get_container),
) -> StreamingResponse:
    query = _query(
        status=status,
        risk=risk,
        result=result,
        date_from=date_from,
        date_to=date_to,
        q=q,
        assigned_to=assigned_to,
        min_score=None,
        max_score=None,
        sort=sort,
        page=1,
        page_size=10_000,
    )
    cases = container.cases.export(query)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "caso",
            "creado",
            "estado",
            "riesgo",
            "resultado",
            "score",
            "umbral",
            "modelo",
            "fuente",
            "asignado",
            "resolucion",
            "hash_sha256",
        ]
    )
    for case in cases:
        writer.writerow(
            [
                case.id,
                case.created_at.isoformat(),
                case.status.label,
                case.risk_level.label,
                case.result.label,
                f"{case.score:.4f}",
                f"{case.threshold:.2f}",
                case.model_version,
                case.source,
                case.assigned_to_name or "",
                case.resolution or "",
                case.image_hash,
            ]
        )
    container.audit.record(
        AuditAction.REPORT_GENERATED,
        actor=user,
        result="ok",
        description=f"Exportacion CSV de {len(cases)} casos",
        detail={"rows": len(cases), "format": "csv"},
    )
    payload = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    filename = f"casos-{datetime.now(UTC).strftime('%Y%m%d-%H%M')}.csv"
    return StreamingResponse(
        iter([payload]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/{case_id}",
    response_model=CaseDetail,
    summary="Consultar un caso completo",
)
def get_case(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> CaseDetail:
    case = container.cases.get(case_id)
    return _detail(case, container)


@router.get(
    "/{case_id}/image",
    summary="Imagen original del caso",
    response_class=Response,
)
def case_image(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> Response:
    case = container.cases.get(case_id)
    payload = container.storage.read(case.original_path)
    if payload is None:
        raise NotFoundError("la imagen original no esta disponible")
    media = _IMAGE_TYPES.get(case.image_format.lower(), "application/octet-stream")
    return Response(
        content=payload,
        media_type=media,
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(
    "/{case_id}/heatmap",
    summary="Mapa de calor del caso",
    response_class=Response,
)
def case_heatmap(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> Response:
    case = container.cases.get(case_id)
    payload = container.storage.read(case.heatmap_path)
    if payload is None:
        raise NotFoundError("el mapa de calor no esta disponible")
    return Response(
        content=payload,
        media_type="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/{case_id}/status",
    response_model=CaseDetail,
    summary="Cambiar el estado del caso",
    description=(
        "Transiciones validas: pendiente -> en revision; en revision, auditoria o "
        "escalado -> auditoria, escalado, confirmado fraude o descartado; un caso "
        "cerrado puede reabrirse a revision (solo supervision). Cerrar, escalar, "
        "enviar a auditoria y reabrir exigen motivo."
    ),
)
def change_status(
    case_id: str,
    payload: StatusChangeRequest,
    request: Request,
    user: User = Depends(require(CASES_TRANSITION)),
    container: Container = Depends(get_container),
) -> CaseDetail:
    ip, agent = client_meta(request)
    case = container.cases.transition(
        case_id,
        payload.status,
        user,
        reason=payload.reason,
        ip_address=ip,
        user_agent=agent,
    )
    return _detail(case, container)


@router.post(
    "/{case_id}/risk",
    response_model=CaseDetail,
    summary="Ajustar la prioridad de revision",
)
def change_risk(
    case_id: str,
    payload: RiskChangeRequest,
    request: Request,
    user: User = Depends(require(CASES_CHANGE_RISK)),
    container: Container = Depends(get_container),
) -> CaseDetail:
    ip, agent = client_meta(request)
    case = container.cases.change_risk(
        case_id,
        payload.risk_level,
        user,
        reason=payload.reason,
        ip_address=ip,
        user_agent=agent,
    )
    return _detail(case, container)


@router.post(
    "/{case_id}/assign",
    response_model=CaseDetail,
    summary="Asignar o liberar el responsable",
)
def assign_case(
    case_id: str,
    payload: AssignRequest,
    request: Request,
    user: User = Depends(require(CASES_ASSIGN)),
    container: Container = Depends(get_container),
) -> CaseDetail:
    ip, agent = client_meta(request)
    case = container.cases.assign(
        case_id,
        str(payload.email) if payload.email else None,
        user,
        ip_address=ip,
        user_agent=agent,
    )
    return _detail(case, container)


@router.get(
    "/{case_id}/notes",
    response_model=list[CaseNoteResponse],
    summary="Observaciones del caso",
)
def list_notes(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> list[CaseNoteResponse]:
    return [CaseNoteResponse(**note.as_dict()) for note in container.cases.notes(case_id)]


@router.post(
    "/{case_id}/notes",
    response_model=CaseNoteResponse,
    status_code=201,
    summary="Agregar una observacion",
)
def create_note(
    case_id: str,
    payload: NoteCreateRequest,
    request: Request,
    user: User = Depends(require(CASES_COMMENT)),
    container: Container = Depends(get_container),
) -> CaseNoteResponse:
    ip, agent = client_meta(request)
    note = container.cases.add_note(
        case_id,
        payload.note,
        user,
        ip_address=ip,
        user_agent=agent,
    )
    return CaseNoteResponse(**note.as_dict())


@router.get(
    "/{case_id}/audit",
    response_model=list[AuditEventResponse],
    summary="Historial auditable del caso",
)
def case_audit(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> list[AuditEventResponse]:
    return [AuditEventResponse(**event.as_dict()) for event in container.cases.history(case_id)]


@router.get(
    "/{case_id}/report",
    summary="Descargar el reporte PDF",
    response_class=Response,
)
def case_report(
    case_id: str,
    user: User = Depends(require(REPORTS_GENERATE)),
    container: Container = Depends(get_container),
) -> Response:
    case = container.cases.get(case_id)
    pdf_bytes, filename = container.reports.render_pdf(case, user)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _detail(case: Case, container: Container) -> CaseDetail:
    detail = {
        **case.as_detail(),
        "notes": [note.as_dict() for note in container.cases.notes(case.id)],
        "history": [event.as_dict() for event in container.cases.history(case.id)],
        "image_url": f"/api/cases/{case.id}/image" if case.original_path else None,
        "heatmap_url": f"/api/cases/{case.id}/heatmap" if case.heatmap_path else None,
    }
    return CaseDetail(**detail)
