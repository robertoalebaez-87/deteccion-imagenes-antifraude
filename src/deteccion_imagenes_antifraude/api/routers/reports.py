"""Envio de reportes por correo."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ...container import Container
from ...domain.models import User
from ...domain.permissions import REPORTS_SEND
from ..deps import client_meta, get_container, require
from ..schemas import SendReportRequest, SendReportResponse

router = APIRouter(tags=["Reportes"])


@router.post(
    "/send-report",
    response_model=SendReportResponse,
    summary="Enviar reporte PDF con evidencia",
    description=(
        "Adjunta el PDF, la imagen original y el heatmap. Solo registra "
        "'Reporte enviado' si el servidor SMTP acepta el mensaje."
    ),
)
def send_report(
    payload: SendReportRequest,
    request: Request,
    user: User = Depends(require(REPORTS_SEND)),
    container: Container = Depends(get_container),
) -> SendReportResponse:
    case = container.cases.get(payload.case_id)
    ip, agent = client_meta(request)
    result = container.reports.send_report(
        case,
        actor=user,
        recipients=[str(item) for item in payload.recipients],
        message=payload.message,
        ip_address=ip,
        user_agent=agent,
    )
    return SendReportResponse(**result)
