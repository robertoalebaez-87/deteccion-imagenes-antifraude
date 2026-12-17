"""Endpoints de casos, evidencia, notas y exportacion."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse

from ...cases import explain_priority
from ...container import Container
from ...domain.clock import utc_now
from ...domain.enums import AuditAction, Role
from ...domain.errors import NotFoundError, ValidationError
from ...domain.models import Case, User
from ...domain.permissions import (
    CASES_ASSIGN,
    CASES_AUDIT,
    CASES_CHANGE_RISK,
    CASES_COMMENT,
    CASES_READ,
    CASES_TRANSITION,
    EXPORT_RUN,
    REPORTS_GENERATE,
)
from ...domain.sla import evaluate_sla, targets_from
from ...report import verification_code
from ...repositories.case_repository import CaseQuery
from ..deps import client_meta, get_container, require
from ..schemas import (
    AssignRequest,
    AuditEventResponse,
    BulkAssignRequest,
    BulkRiskRequest,
    CaseDetail,
    CaseFeedbackRequest,
    CaseFeedbackResponse,
    CaseLinkRequest,
    CaseLinkResponse,
    CaseListResponse,
    CaseNoteResponse,
    CaseSummary,
    NoteCreateRequest,
    ResponsibleOption,
    RiskChangeRequest,
    SimilarCase,
    StatusChangeRequest,
    ValidationRequest,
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
    image_hash: str | None,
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
        image_hash=image_hash,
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
        Literal["pending", "in_review", "escalated", "closed", "definitive", "returned"] | None,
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
    assigned_to: Annotated[
        str | None,
        Query(max_length=254, description="Responsable del caso (correo electronico)"),
    ] = None,
    responsable: Annotated[
        str | None,
        Query(
            max_length=254,
            include_in_schema=False,
            description="Alias en espanol de assigned_to",
        ),
    ] = None,
    hash_value: Annotated[
        str | None,
        Query(
            alias="hash",
            max_length=128,
            description=(
                "Hash SHA-256 de la evidencia: completo (busqueda exacta) o "
                "parcial (busqueda por contenido)"
            ),
        ),
    ] = None,
    min_score: Annotated[float | None, Query(ge=0, le=1)] = None,
    max_score: Annotated[float | None, Query(ge=0, le=1)] = None,
    sort: Annotated[
        Literal["newest", "oldest", "score_desc", "score_asc", "risk", "queue", "updated"],
        Query(description="`queue` ordena por riesgo, antiguedad y score"),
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
        assigned_to=assigned_to or responsable,
        image_hash=hash_value,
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
    hash_value: Annotated[
        str | None, Query(alias="hash", max_length=128, description="Hash SHA-256 exacto o parcial")
    ] = None,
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
        image_hash=hash_value,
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
            "clasificacion_humana",
            "validacion_auditor",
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
                case.decision.label if case.decision else "",
                case.audit_validation.label if case.audit_validation else "",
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
    "/responsibles",
    response_model=list[ResponsibleOption],
    summary="Responsables disponibles para filtrar casos",
    description=(
        "Usuarios activos que pueden ser responsables de un caso (analistas, "
        "supervisores y administradores). Alimenta el filtro 'Responsable'."
    ),
)
def list_responsibles(
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> list[ResponsibleOption]:
    candidates = [
        user
        for user in container.auth.list_users()
        if user.is_active and user.role in (Role.ANALYST, Role.SUPERVISOR, Role.ADMIN)
    ]
    return [
        ResponsibleOption(
            email=user.email,
            full_name=user.full_name,
            role=user.role.value,
            role_label=user.role.label,
        )
        for user in sorted(candidates, key=lambda item: item.full_name.lower())
    ]


@router.post(
    "/bulk/assign",
    summary="Asignar un responsable a varios casos",
)
def bulk_assign(
    payload: BulkAssignRequest,
    request: Request,
    user: User = Depends(require(CASES_ASSIGN)),
    container: Container = Depends(get_container),
) -> dict:
    ip, agent = client_meta(request)
    return container.cases.bulk_assign(
        payload.case_ids,
        payload.email,
        user,
        ip_address=ip,
        user_agent=agent,
    )


@router.post(
    "/bulk/risk",
    summary="Cambiar la prioridad de varios casos",
)
def bulk_risk(
    payload: BulkRiskRequest,
    request: Request,
    user: User = Depends(require(CASES_CHANGE_RISK)),
    container: Container = Depends(get_container),
) -> dict:
    ip, agent = client_meta(request)
    return container.cases.bulk_change_risk(
        payload.case_ids,
        payload.risk_level,
        user,
        reason=payload.reason,
        ip_address=ip,
        user_agent=agent,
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


@router.get(
    "/{case_id}/similar",
    response_model=list[SimilarCase],
    summary="Casos visualmente similares (pHash)",
    description=(
        "Compara la huella perceptual del caso con las demas evidencias usando "
        "la distancia de Hamming. Devuelve el porcentaje de similitud y datos "
        "básicos de cada caso. Es una señal de priorización, no una prueba."
    ),
)
def similar_cases(
    case_id: str,
    threshold: Annotated[float, Query(ge=0.5, le=1.0)] = 0.9,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> list[SimilarCase]:
    return [
        SimilarCase(**item)
        for item in container.cases.similar_cases(case_id, threshold=threshold, limit=limit)
    ]


@router.post(
    "/{case_id}/status",
    response_model=CaseDetail,
    summary="Cambiar el estado del caso",
    description=(
        "Cadena de revision: el analista clasifica (Real/Fake) y cierra o escala "
        "a supervision; el supervisor clasifica y cierra; administracion puede "
        "cerrar en cualquier nivel. Todo cierre queda pendiente de validacion del "
        "auditor. La escalacion exige nota y el cierre exige clasificacion y "
        "observaciones. Un cierre definitivo puede reabrirse (solo administracion)."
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
        decision=payload.decision,
        ip_address=ip,
        user_agent=agent,
    )
    return _detail(case, container)


@router.post(
    "/{case_id}/validate",
    response_model=CaseDetail,
    summary="Validar el cierre (auditoria)",
    description=(
        "El auditor es la autoridad final: confirma la decision (cierre "
        "definitivo) o la rechaza devolviendo el caso a revision con motivo "
        "obligatorio."
    ),
)
def validate_case(
    case_id: str,
    payload: ValidationRequest,
    request: Request,
    user: User = Depends(require(CASES_AUDIT)),
    container: Container = Depends(get_container),
) -> CaseDetail:
    ip, agent = client_meta(request)
    case = container.cases.validate(
        case_id,
        user,
        confirmed=payload.confirmed,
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
    summary="Asignar el responsable obligatorio",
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
        str(payload.email),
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


@router.patch(
    "/{case_id}/notes/{note_id}",
    response_model=CaseNoteResponse,
    summary="Editar una observacion",
    description=(
        "Solo el autor de la observacion o administracion pueden editarla. La "
        "edicion queda registrada en el historial auditable con el texto anterior "
        "y el nuevo."
    ),
)
def update_note(
    case_id: str,
    note_id: int,
    payload: NoteCreateRequest,
    request: Request,
    user: User = Depends(require(CASES_COMMENT)),
    container: Container = Depends(get_container),
) -> CaseNoteResponse:
    ip, agent = client_meta(request)
    note = container.cases.edit_note(
        case_id,
        note_id,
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


@router.get(
    "/{case_id}/verify",
    summary="Codigo de verificacion del reporte",
)
def verify_case(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> dict[str, str]:
    case = container.cases.get(case_id)
    return {
        "case_id": case.id,
        "algorithm": "sha256-16",
        "code": verification_code(_verification_record(case)),
    }


@router.get(
    "/{case_id}/package",
    summary="Descargar paquete de evidencia verificable (ZIP)",
    response_class=StreamingResponse,
)
def case_package(
    case_id: str,
    user: User = Depends(require(REPORTS_GENERATE)),
    container: Container = Depends(get_container),
) -> StreamingResponse:
    case = container.cases.get(case_id)
    pdf_bytes, _ = container.reports.render_pdf(case, user)
    original = container.storage.read(case.original_path)
    heatmap = container.storage.read(case.heatmap_path)
    generated = datetime.now(UTC).isoformat()
    code = verification_code(_verification_record(case))

    files: dict[str, bytes] = {
        "report.pdf": pdf_bytes,
        "metadata.json": json.dumps(
            {
                "case": case.as_detail(),
                "verification_code": code,
                "generated_at": generated,
                "generated_by": user.email,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ).encode("utf-8"),
    }
    if original:
        suffix = Path(case.original_path or "").suffix or ".bin"
        files[f"original{suffix}"] = original
    if heatmap:
        files["heatmap.png"] = heatmap

    manifest = {
        "case_id": case.id,
        "verification_code": code,
        "algorithm": "sha256",
        "generated_at": generated,
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    files["manifest.json"] = json.dumps(
        manifest, ensure_ascii=False, indent=2, sort_keys=True
    ).encode("utf-8")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{case.id}-paquete.zip"'},
    )


@router.get(
    "/{case_id}/feedback",
    response_model=CaseFeedbackResponse,
    summary="Retroalimentacion del analista sobre el modelo",
)
def case_feedback(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> CaseFeedbackResponse:
    current = container.feedback.get(case_id)
    if current is None:
        return CaseFeedbackResponse(available=False, case_id=case_id)
    return CaseFeedbackResponse(**current.as_dict())


@router.post(
    "/{case_id}/feedback",
    response_model=CaseFeedbackResponse,
    summary="Registrar acuerdo o desacuerdo con el modelo",
)
def record_case_feedback(
    case_id: str,
    payload: CaseFeedbackRequest,
    user: User = Depends(require(CASES_COMMENT)),
    container: Container = Depends(get_container),
) -> CaseFeedbackResponse:
    saved = container.feedback.record(
        case_id,
        agreement=payload.agreement,
        final_label=payload.final_label,
        reason=payload.reason,
        actor=user,
    )
    return CaseFeedbackResponse(**saved.as_dict())


@router.get(
    "/{case_id}/links",
    response_model=list[CaseLinkResponse],
    summary="Casos vinculados",
)
def case_links(
    case_id: str,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> list[CaseLinkResponse]:
    return [CaseLinkResponse(**item.as_dict()) for item in container.links.for_case(case_id)]


@router.post(
    "/{case_id}/links",
    response_model=list[CaseLinkResponse],
    status_code=201,
    summary="Vincular un caso",
)
def link_case(
    case_id: str,
    payload: CaseLinkRequest,
    user: User = Depends(require(CASES_COMMENT)),
    container: Container = Depends(get_container),
) -> list[CaseLinkResponse]:
    container.links.link(case_id, payload.linked_case_id, payload.reason, user)
    return [CaseLinkResponse(**item.as_dict()) for item in container.links.for_case(case_id)]


@router.delete(
    "/{case_id}/links/{linked_case_id}",
    status_code=204,
    summary="Desvincular un caso",
)
def unlink_case(
    case_id: str,
    linked_case_id: str,
    user: User = Depends(require(CASES_COMMENT)),
    container: Container = Depends(get_container),
) -> Response:
    container.links.unlink(case_id, linked_case_id, user)
    return Response(status_code=204)


def _verification_record(case: Case) -> dict[str, object]:
    """Campos inmutables que cubre el codigo de verificacion."""
    return {
        "case_id": case.id,
        "image_hash": case.image_hash,
        "model_version": case.model_version,
        "threshold": case.threshold,
        "audit_line": case.audit_line,
    }


def _detail(case: Case, container: Container) -> CaseDetail:
    settings = container.settings
    detail = {
        **case.as_detail(),
        # Los casos anteriores al desglose se explican al leerlos.
        "explanation": {
            **case.explanation,
            "priority": case.explanation.get("priority")
            or explain_priority(case.score, case.threshold, case.low_confidence),
        },
        "notes": [note.as_dict() for note in container.cases.notes(case.id)],
        "history": [event.as_dict() for event in container.cases.history(case.id)],
        "image_url": f"/api/cases/{case.id}/image" if case.original_path else None,
        "heatmap_url": f"/api/cases/{case.id}/heatmap" if case.heatmap_path else None,
        "sla": evaluate_sla(
            created_at=case.created_at,
            assigned_at=case.assigned_at,
            closed_at=case.closed_at,
            now=utc_now(),
            targets=targets_from(
                assignment_minutes=settings.sla_assignment_minutes,
                review_hours=settings.sla_review_hours,
                close_hours=settings.sla_close_hours,
            ),
        ),
        "activation": container.analysis.activation_summary(case),
        "similar_cases": container.cases.similar_cases(case.id),
        "watchlist_hits": [hit.as_dict() for hit in container.watchlist.hits_for_case(case.id)],
    }
    return CaseDetail(**detail)
