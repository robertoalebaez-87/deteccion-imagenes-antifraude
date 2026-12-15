"""Salud y capacidades del despliegue."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ... import __version__
from ...container import Container
from ...domain.clock import to_iso, utc_now
from ...domain.enums import CaseStatus, RiskLevel, Role
from ..deps import CurrentUser, get_container
from ..schemas import CapabilitiesResponse, SaludResponse

router = APIRouter(tags=["Sistema"])


@router.get("/health", response_model=SaludResponse, summary="Estado del servicio")
def health() -> SaludResponse:
    return SaludResponse(
        status="ok",
        version=__version__,
        time=to_iso(utc_now()) or "",
    )


@router.get(
    "/capabilities",
    response_model=CapabilitiesResponse,
    summary="Capacidades y catalogos",
)
def capabilities(
    _: CurrentUser,
    container: Container = Depends(get_container),
) -> CapabilitiesResponse:
    email = container.reports.capabilities()
    settings = container.settings
    threshold = container.analytics.threshold_summary()
    return CapabilitiesResponse(
        detectors=container.detection.capabilities,
        email_configured=bool(email["email_configured"]),
        smtp_from=email.get("smtp_from"),
        roles=[role.value for role in Role],
        statuses=[status.value for status in CaseStatus],
        risk_levels=[risk.value for risk in RiskLevel],
        max_upload_bytes=settings.max_upload_bytes,
        max_batch_files=settings.max_batch_files,
        threshold=threshold["active"],
        frozen_threshold=threshold["frozen"],
        threshold_consistent=threshold["consistent"],
    )
