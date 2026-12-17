"""Endpoints de analisis de imagenes."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from ...config import load_config
from ...container import Container
from ...domain.enums import EvidenceSource
from ...domain.errors import PlatformError, ValidationError
from ...domain.models import User
from ...domain.permissions import ANALYSIS_RUN
from ...services.analysis_job_service import PendingUpload
from ..deps import client_meta, get_container, require
from ..schemas import (
    AnalyzeResponse,
    BatchAnalysisResponse,
    BatchJobResponse,
    BatchJobStatusResponse,
    UrlPreviewRequest,
)
from ..uploads import read_upload

router = APIRouter(prefix="/analyze", tags=["Análisis"])


@router.post(
    "",
    response_model=AnalyzeResponse,
    summary="Analizar una imagen y crear un caso",
    description=(
        "Acepta exactamente una evidencia: un archivo (`image`) o una URL "
        "`http(s)` (`imagen_url`). La URL se descarga con proteccion anti-SSRF, "
        "timeout y limite de tamano, y se procesa con el mismo flujo que un "
        "archivo local. Si el SHA-256 ya existe, responde 409 con los datos del "
        "caso coincidente y solo crea otro caso con `confirm_duplicate=true`."
    ),
)
async def analyze(
    request: Request,
    image: Annotated[UploadFile | None, File(description="JPEG, PNG o WebP (maximo 10 MB)")] = None,
    imagen_url: Annotated[
        str | None, Form(description="URL http(s) de la imagen a analizar")
    ] = None,
    assigned_to: Annotated[
        str | None, Form(description="Correo del responsable obligatorio del caso")
    ] = None,
    tau: Annotated[float | None, Form(description="Umbral tau en [0, 1]")] = None,
    confirm_duplicate: Annotated[
        bool,
        Form(description="Confirma el alta aunque el SHA-256 ya exista"),
    ] = False,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> AnalyzeResponse:
    if image is None and not (imagen_url or "").strip():
        raise ValidationError("envia una evidencia: un archivo de imagen o una URL")
    if image is not None and (imagen_url or "").strip():
        raise ValidationError("envia una sola evidencia: archivo o URL, no ambas")

    ip, agent = client_meta(request)
    evidence_source = EvidenceSource.LOCAL
    source_url: str | None = None
    downloaded_at = None
    if image is not None:
        payload = await read_upload(image, container.settings.max_upload_bytes)
        filename = image.filename or "imagen"
        content_type = image.content_type or ""
    else:
        fetched = await run_in_threadpool(container.url_fetcher.fetch, imagen_url or "")
        payload = fetched.payload
        filename = fetched.filename
        content_type = fetched.content_type
        evidence_source = EvidenceSource.URL
        source_url = fetched.url
        downloaded_at = fetched.downloaded_at

    result = await run_in_threadpool(
        container.analysis.analyze,
        payload=payload,
        filename=filename,
        content_type=content_type,
        actor=user,
        assigned_to=assigned_to,
        tau=tau,
        evidence_source=evidence_source,
        source_url=source_url,
        downloaded_at=downloaded_at,
        confirm_duplicate=confirm_duplicate,
        ip_address=ip,
        user_agent=agent,
    )
    return AnalyzeResponse(**result)


@router.post(
    "/url-preview",
    summary="Vista previa de una imagen remota",
    description=(
        "Descarga la URL con las mismas validaciones de seguridad del analisis "
        "(solo http/https, sin redes internas, timeout y limite de tamano) y "
        "devuelve la imagen para previsualizarla."
    ),
    response_class=Response,
)
async def preview_url(
    payload: UrlPreviewRequest,
    _: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> Response:
    fetched = await run_in_threadpool(container.url_fetcher.fetch, payload.url)
    return Response(
        content=fetched.payload,
        media_type=fetched.content_type,
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/batch/async",
    response_model=BatchJobResponse,
    status_code=202,
    summary="Analizar un lote en segundo plano",
    description=(
        "Guarda las imagenes, crea un lote y lo procesa en un hilo. Consulta el "
        "progreso en /api/analyze/jobs/{job_id}."
    ),
)
async def analyze_batch_async(
    images: Annotated[list[UploadFile], File(description="Imagenes del lote")],
    request: Request,
    assigned_to: Annotated[str | None, Form()] = None,
    tau: Annotated[float | None, Form()] = None,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> BatchJobResponse:
    if not images:
        raise ValidationError("no se recibio ninguna imagen")
    if len(images) > container.settings.max_batch_files:
        raise ValidationError(f"maximo {container.settings.max_batch_files} imagenes por lote")
    if tau is not None and not 0.0 <= tau <= 1.0:
        raise ValidationError("tau debe estar en [0, 1]")

    work_dir = Path(tempfile.mkdtemp(prefix="antifraude_job_"))
    uploads: list[PendingUpload] = []
    try:
        for index, upload in enumerate(images):
            payload = await read_upload(upload, container.settings.max_upload_bytes)
            destination = work_dir / f"{index:02d}.bin"
            destination.write_bytes(payload)
            uploads.append(
                PendingUpload(
                    filename=upload.filename or destination.name,
                    content_type=upload.content_type or "",
                    path=destination,
                )
            )
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise

    ip, agent = client_meta(request)
    job = container.jobs.start(
        uploads,
        work_dir=work_dir,
        actor=user,
        assigned_to=assigned_to,
        tau=tau,
        ip_address=ip,
        user_agent=agent,
    )
    return BatchJobResponse(**job.as_dict())


@router.get(
    "/jobs/{job_id}",
    response_model=BatchJobStatusResponse,
    summary="Estado de un lote asincrono",
)
def batch_job_status(
    job_id: str,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> BatchJobStatusResponse:
    return BatchJobStatusResponse(**container.jobs.status(job_id, user))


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
