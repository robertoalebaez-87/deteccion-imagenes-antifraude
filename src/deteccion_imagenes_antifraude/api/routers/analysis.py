"""Endpoints de analisis de imagenes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ...config import load_config
from ...container import Container
from ...domain.errors import PlatformError, ValidationError
from ...domain.models import User
from ...domain.permissions import ANALYSIS_RUN
from ..deps import client_meta, get_container, require
from ..schemas import AnalyzeResponse, BatchAnalysisResponse
from ..uploads import read_upload

router = APIRouter(prefix="/analyze", tags=["Análisis"])


@router.post(
    "",
    response_model=AnalyzeResponse,
    summary="Analizar una imagen y crear un caso",
    description=(
        "Ejecuta el modelo Real/Fake, calcula metadatos y forense, genera el heatmap, "
        "persiste la evidencia y crea el caso con un responsable obligatorio en "
        "revision del analista."
    ),
)
async def analyze(
    image: Annotated[UploadFile, File(description="JPEG, PNG o WebP (maximo 10 MB)")],
    request: Request,
    assigned_to: Annotated[
        str | None, Form(description="Correo del responsable obligatorio del caso")
    ] = None,
    tau: Annotated[float | None, Form(description="Umbral tau en [0, 1]")] = None,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> AnalyzeResponse:
    payload = await read_upload(image, container.settings.max_upload_bytes)
    ip, agent = client_meta(request)
    result = await run_in_threadpool(
        container.analysis.analyze,
        payload=payload,
        filename=image.filename or "imagen",
        content_type=image.content_type or "",
        actor=user,
        assigned_to=assigned_to,
        tau=tau,
        ip_address=ip,
        user_agent=agent,
    )
    return AnalyzeResponse(**result)


@router.post(
    "/batch",
    response_model=BatchAnalysisResponse,
    summary="Analizar un lote de imagenes",
    description="Procesa hasta 20 imagenes y devuelve resultados y errores por archivo.",
)
async def analyze_batch(
    images: Annotated[list[UploadFile], File(description="Imagenes del lote")],
    request: Request,
    assigned_to: Annotated[
        str | None, Form(description="Correo del responsable obligatorio del lote")
    ] = None,
    tau: Annotated[float | None, Form()] = None,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> BatchAnalysisResponse:
    if not images:
        raise ValidationError("no se recibio ninguna imagen")
    if len(images) > container.settings.max_batch_files:
        raise ValidationError(f"maximo {container.settings.max_batch_files} imagenes por lote")
    ip, agent = client_meta(request)
    results: list[AnalyzeResponse] = []
    errors: list[dict[str, object]] = []
    threshold = 0.5
    for upload in images:
        try:
            payload = await read_upload(upload, container.settings.max_upload_bytes)
            result = await run_in_threadpool(
                container.analysis.analyze,
                payload=payload,
                filename=upload.filename or "imagen",
                content_type=upload.content_type or "",
                actor=user,
                assigned_to=assigned_to,
                tau=tau,
                ip_address=ip,
                user_agent=agent,
            )
            results.append(AnalyzeResponse(**result))
            threshold = float(result["case"]["threshold"])
        except PlatformError as exc:
            errors.append(
                {
                    "filename": upload.filename or "imagen",
                    "error": exc.message,
                    "code": exc.code,
                }
            )
        except Exception:  # el lote continua ante fallos aislados
            errors.append(
                {
                    "filename": upload.filename or "imagen",
                    "error": "fallo inesperado durante el analisis",
                    "code": 5,
                }
            )
    threshold = tau if tau is not None else load_config().threshold
    return BatchAnalysisResponse(
        results=results, errors=errors, threshold=threshold, total=len(images)
    )
