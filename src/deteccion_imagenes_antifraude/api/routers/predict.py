"""API v1: contrato delgado de prediccion y salud.

La version v1 expone solo lo esencial de una prediccion (`etiqueta`,
`probabilidad`, `modelo`) y un contrato tipado para la salud. Reutiliza el
flujo auditable existente: cada prediccion sigue creando su caso y su registro.
Para el detalle completo se mantiene `/api/analyze`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ... import __version__
from ...container import Container
from ...domain.clock import to_iso, utc_now
from ...domain.models import User
from ...domain.permissions import ANALYSIS_RUN
from ..deps import client_meta, get_container, require
from ..schemas import PrediccionResponse, SaludResponse
from ..uploads import read_upload

router = APIRouter(prefix="/api/v1", tags=["API v1"])


@router.get(
    "/health",
    response_model=SaludResponse,
    summary="Estado del servicio (v1)",
    description="Contrato de salud versionado: `status`, `version` y `time`.",
)
def health() -> SaludResponse:
    """Devuelve el estado del servicio con la version de la aplicacion."""
    return SaludResponse(status="ok", version=__version__, time=to_iso(utc_now()) or "")


@router.post(
    "/predict",
    response_model=PrediccionResponse,
    summary="Prediccion delgada (v1)",
    description=(
        "Analiza una imagen a traves del flujo auditable y responde solo el "
        "contrato minimo: `etiqueta`, `probabilidad` en [0, 1] y `modelo`. "
        "Para el detalle completo (metadatos, explicabilidad, evidencia) usa "
        "`/api/analyze`."
    ),
)
async def predict(
    request: Request,
    image: Annotated[UploadFile, File(description="JPEG, PNG o WebP")],
    assigned_to: Annotated[
        str | None, Form(description="Responsable del caso; por defecto, el actor")
    ] = None,
    tau: Annotated[float | None, Form(description="Umbral tau en [0, 1]", ge=0.0, le=1.0)] = None,
    confirm_duplicate: Annotated[
        bool, Form(description="Confirma el alta aunque el SHA-256 ya exista")
    ] = False,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> PrediccionResponse:
    """Ejecuta el analisis y proyecta el resultado al contrato v1."""
    payload = await read_upload(image, container.settings.max_upload_bytes)
    ip, agent = client_meta(request)
    result = await run_in_threadpool(
        container.analysis.analyze,
        payload=payload,
        filename=image.filename or "imagen",
        content_type=image.content_type or "",
        actor=user,
        assigned_to=assigned_to or user.email,
        tau=tau,
        confirm_duplicate=confirm_duplicate,
        ip_address=ip,
        user_agent=agent,
    )
    case = result["case"]
    return PrediccionResponse(
        etiqueta=str(case["result"]),
        probabilidad=float(case["score"]),
        modelo=str(case["model_version"]),
    )
