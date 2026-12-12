"""Endpoints heredados de la primera interfaz web.

Se conservan con la misma forma de respuesta para no romper integraciones ni
automatizaciones existentes. Toda la logica nueva vive en los servicios; estos
adaptadores solo traducen DTOs.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ...cases import notes_path_for
from ...config import load_config
from ...container import Container
from ...domain.errors import PlatformError, ValidationError
from ...domain.models import User
from ...domain.permissions import (
    ANALYSIS_RUN,
    AUDIT_READ,
    CASES_COMMENT,
    CASES_READ,
    DASHBOARD_READ,
    REPORTS_GENERATE,
)
from ...report import build_report_pdf
from ..deps import client_meta, get_container, require
from ..uploads import read_upload

router = APIRouter(tags=["Compatibilidad"], deprecated=True)


class LegacyNoteRequest(BaseModel):
    case_id: str
    note: str


@router.post("/predict", summary="[heredado] Analizar una imagen")
async def predict(
    image: Annotated[UploadFile, File(...)],
    request: Request,
    assigned_to: Annotated[str | None, Form()] = None,
    tau: Annotated[float | None, Form()] = None,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> dict[str, Any]:
    payload = await read_upload(image, container.settings.max_upload_bytes)
    ip, agent = client_meta(request)
    result = await run_in_threadpool(
        container.analysis.analyze,
        payload=payload,
        filename=image.filename or "imagen",
        content_type=image.content_type or "",
        actor=user,
        # La compatibilidad heredada no pide responsable: se asigna al actor.
        assigned_to=assigned_to or user.email,
        tau=tau,
        ip_address=ip,
        user_agent=agent,
    )
    return _legacy_record(result, container)


@router.post("/predict/batch", summary="[heredado] Analizar un lote")
async def predict_batch(
    images: Annotated[list[UploadFile], File(...)],
    request: Request,
    assigned_to: Annotated[str | None, Form()] = None,
    tau: Annotated[float | None, Form()] = None,
    user: User = Depends(require(ANALYSIS_RUN)),
    container: Container = Depends(get_container),
) -> dict[str, Any]:
    if not images:
        raise ValidationError("no se recibio ninguna imagen")
    if len(images) > container.settings.max_batch_files:
        raise ValidationError(f"maximo {container.settings.max_batch_files} imagenes por lote")
    ip, agent = client_meta(request)
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    threshold = load_config().threshold
    for upload in images:
        try:
            payload = await read_upload(upload, container.settings.max_upload_bytes)
            result = await run_in_threadpool(
                container.analysis.analyze,
                payload=payload,
                filename=upload.filename or "imagen",
                content_type=upload.content_type or "",
                actor=user,
                assigned_to=assigned_to or user.email,
                tau=tau,
                ip_address=ip,
                user_agent=agent,
            )
            threshold = float(result["case"]["threshold"])
            results.append({"filename": upload.filename, **_legacy_record(result, container)})
        except PlatformError as exc:
            errors.append(
                {
                    "filename": upload.filename,
                    "error": exc.message,
                    "code": exc.code,
                }
            )
        except Exception:  # errores aislados no rompen el lote
            errors.append(
                {
                    "filename": upload.filename,
                    "error": "fallo inesperado durante el analisis",
                    "code": 5,
                }
            )
    if tau is not None:
        threshold = tau
    return {"results": results, "errors": errors, "threshold": threshold}


@router.get("/metrics", summary="[heredado] Metricas del piloto")
def metrics(
    _: User = Depends(require(DASHBOARD_READ)),
    container: Container = Depends(get_container),
) -> dict[str, Any]:
    snapshot = container.dashboard.snapshot()
    kpis = snapshot["kpis"]
    return {
        "cases": kpis["total"],
        "fake": kpis["fake"],
        "real": kpis["real"],
        "low_confidence": kpis["low_confidence"],
        "external": kpis["external"],
        "mean_score": kpis["avg_score"],
        "priority": {
            "critical": kpis["critical"],
            "high": kpis["high"],
            "medium": kpis["medium"],
            "low": kpis["low"],
        },
        "score_bins": snapshot["score_bins"],
        "by_day": [
            {"date": item["date"], "cases": item["total"], "fake": item["fake"]}
            for item in snapshot["daily"]
        ],
        "avg_latency_ms": kpis["avg_latency_ms"],
    }


@router.get("/cases", summary="[heredado] Registro historico de casos")
def legacy_cases(
    date_from: str | None = None,
    date_to: str | None = None,
    min_score: float | None = None,
    max_score: float | None = None,
    label: str | None = None,
    limit: int = 50,
    _: User = Depends(require(CASES_READ)),
    container: Container = Depends(get_container),
) -> dict[str, Any]:
    if label is not None and label not in ("real", "fake"):
        raise ValidationError("label debe ser 'real' o 'fake'")
    if min_score is not None and not 0 <= min_score <= 1:
        raise ValidationError("min_score debe estar en [0, 1]")
    if max_score is not None and not 0 <= max_score <= 1:
        raise ValidationError("max_score debe estar en [0, 1]")
    limit = max(1, min(limit, 500))
    from ...repositories.case_repository import CaseQuery

    cases, total = container.cases.list(
        CaseQuery(
            date_from=date_from,
            date_to=date_to,
            min_score=min_score,
            max_score=max_score,
            result=label,
            page_size=limit,
        )
    )
    payload_cases = []
    for case in cases:
        detail = case.as_detail()
        detail.update(
            {
                "case_id": case.id,
                "label": case.result.value,
                "priority": case.risk_level.value,
                "notes": [note.as_dict() for note in container.cases.notes(case.id)],
            }
        )
        payload_cases.append(detail)
    return {"total": total, "returned": len(payload_cases), "cases": payload_cases}


@router.post("/notes", status_code=201, summary="[heredado] Observacion del analista")
def legacy_note(
    payload: LegacyNoteRequest,
    request: Request,
    user: User = Depends(require(CASES_COMMENT)),
    container: Container = Depends(get_container),
) -> dict[str, Any]:
    ip, agent = client_meta(request)
    note = container.cases.add_note(
        payload.case_id,
        payload.note,
        user,
        ip_address=ip,
        user_agent=agent,
    )
    return note.as_dict()


@router.get("/audit/export", summary="[heredado] Descargar audit.jsonl")
def export_audit(
    _: User = Depends(require(AUDIT_READ)),
    container: Container = Depends(get_container),
) -> FileResponse:
    path = Path(load_config().audit_path)
    if not path.is_file():
        raise ValidationError("todavia no hay registro auditable")
    return FileResponse(path, media_type="application/x-ndjson", filename="audit.jsonl")


@router.post("/report/pdf", summary="[heredado] Generar PDF con imagen subida")
async def legacy_report_pdf(
    image: Annotated[UploadFile, File(...)],
    record: Annotated[str, Form(...)],
    user: User = Depends(require(REPORTS_GENERATE)),
    heatmap: Annotated[str | None, Form()] = None,
    container: Container = Depends(get_container),
) -> Response:
    try:
        data = json.loads(record)
    except json.JSONDecodeError as exc:
        raise ValidationError("el registro del caso no es JSON valido") from exc
    if not isinstance(data, dict) or "audit_line" not in data or "image_hash" not in data:
        raise ValidationError("faltan campos del caso (audit_line, image_hash)")
    config = load_config()
    audit_path = Path(config.audit_path)
    try:
        line_number = int(data["audit_line"])
        score = float(data["score"])
    except (TypeError, ValueError) as exc:
        raise ValidationError("audit_line o score invalidos") from exc
    stored = _audit_line(audit_path, line_number)
    if (
        stored is None
        or stored.get("image_hash") != data["image_hash"]
        or abs(float(stored.get("score", -1)) - score) > 1e-6
    ):
        raise ValidationError("el caso no coincide con el registro auditable")
    payload = await read_upload(image, container.settings.max_upload_bytes)
    if Path(image.filename or "").suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ValidationError("formato no soportado: usa JPEG, PNG o WebP")

    case_id = str(data.get("case_id") or data.get("id") or "")
    notes: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    metadata = None
    detections = None
    explanation = None
    case = None
    if case_id:
        case = container.cases_repository.get(case_id)
    if case is not None:
        notes = [note.as_dict() for note in container.cases.notes(case.id)]
        history = [event.as_dict() for event in container.audit.for_case(case.id)]
        metadata = case.metadata
        detections = case.detections
        explanation = case.explanation
        data = {**case.as_detail(), **data, "case_id": case.id, "priority": case.risk_level.value}
    else:
        notes_path = notes_path_for(audit_path)
        if notes_path.is_file():
            from ...cases import load_notes

            notes = load_notes(notes_path).get(case_id, [])
    pdf_bytes = await run_in_threadpool(
        build_report_pdf,
        data,
        payload,
        heatmap,
        notes,
    )
    if metadata:
        pdf_bytes = await run_in_threadpool(
            build_report_pdf,
            data,
            payload,
            heatmap,
            notes,
            metadata=metadata,
            detections=detections,
            explanation=explanation,
            history=history,
            generated_by=f"{user.full_name} <{user.email}>",
        )
    filename = f"{case_id or 'reporte'}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _legacy_record(result: dict[str, Any], container: Container) -> dict[str, Any]:
    case = result["case"]
    stored = container.cases_repository.get(case["id"])
    heatmap = container.storage.read(stored.heatmap_path) if stored else None
    data_url = None
    if heatmap:
        encoded = base64.b64encode(heatmap).decode("ascii")
        data_url = f"data:image/png;base64,{encoded}"
    return {
        **result["record"],
        "case_id": case["id"],
        "priority": result["priority"],
        "explanation": result["explanation"],
        "saliency_png": data_url,
    }


def _audit_line(path: Path, number: int) -> dict[str, Any] | None:
    if not path.is_file() or number < 1:
        return None
    with path.open(encoding="utf-8") as handle:
        for index, raw in enumerate(handle, start=1):
            if index == number:
                try:
                    item = json.loads(raw)
                except json.JSONDecodeError:
                    return None
                return item if isinstance(item, dict) else None
    return None
