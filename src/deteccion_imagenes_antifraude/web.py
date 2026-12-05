"""Interfaz web de triage: sube imagenes y consulta el scoring auditable."""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .config import load_config
from .entities import Configuration
from .errors import ConfigurationError, InvalidInputError, SourcesUnavailableError
from .explain import explain_evaluation
from .inference import evaluate_and_audit, saliency_overlay

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_BATCH_FILES = 20
ALLOWED_CONTENT_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
ALLOWED_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp"})

STATIC_DIR = Path(__file__).parent / "web"

app = FastAPI(title="Deteccion imagenes antifraude", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """Sirve la interfaz de triage."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    """Estado del servicio."""
    return {"status": "ok"}


def _error(status: int, message: str, code: int) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": message, "code": code})


def _config_with_tau(tau: float | None) -> Configuration:
    if tau is not None and not 0.0 <= tau <= 1.0:
        raise _error(422, "tau debe estar en [0, 1]", 2)
    config = load_config()
    return replace(config, threshold=tau) if tau is not None else config


async def _evaluate_upload(upload: UploadFile, config: Configuration) -> dict[str, object]:
    """Valida, evalua y audita un archivo subido. Lanza HTTPException si falla."""
    content_type = (upload.content_type or "").lower()
    suffix = Path(upload.filename or "").suffix.lower()
    if content_type not in ALLOWED_CONTENT_TYPES or suffix not in ALLOWED_SUFFIXES:
        raise _error(422, "formato no soportado: usa JPEG, PNG o WebP", 2)

    payload = await upload.read(MAX_UPLOAD_BYTES + 1)
    if not payload:
        raise _error(422, "el archivo esta vacio", 2)
    if len(payload) > MAX_UPLOAD_BYTES:
        raise _error(413, "la imagen supera el limite de 10 MB", 2)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temporary:
        temporary.write(payload)
        temp_path = Path(temporary.name)
    try:
        outcome = await run_in_threadpool(evaluate_and_audit, temp_path, config)
        saliency = None
        if outcome.evaluation.source == "local":
            saliency = await run_in_threadpool(saliency_overlay, temp_path)
        return {
            **outcome.evaluation.as_record(),
            "audit_line": outcome.audit_line,
            "explanation": explain_evaluation(
                outcome.evaluation, has_saliency=saliency is not None
            ),
            "saliency_png": saliency,
        }
    except InvalidInputError as exc:
        raise _error(422, str(exc), exc.exit_code) from exc
    except SourcesUnavailableError as exc:
        raise _error(503, str(exc), exc.exit_code) from exc
    except ConfigurationError as exc:
        raise _error(500, str(exc), exc.exit_code) from exc
    finally:
        temp_path.unlink(missing_ok=True)


@app.get("/audit/export")
def export_audit() -> FileResponse:
    """Descarga el registro auditable JSONL acumulado en disco."""
    path = Path(load_config().audit_path)
    if not path.is_file():
        raise _error(404, "todavia no hay registro auditable", 1)
    return FileResponse(path, media_type="application/x-ndjson", filename="audit.jsonl")


@app.post("/predict")
async def predict(
    image: Annotated[UploadFile, File(...)],
    tau: Annotated[float | None, Form()] = None,
) -> dict[str, object]:
    """Evalua la imagen subida y devuelve el registro auditable."""
    return await _evaluate_upload(image, _config_with_tau(tau))


@app.post("/predict/batch")
async def predict_batch(
    images: Annotated[list[UploadFile], File(...)],
    tau: Annotated[float | None, Form()] = None,
) -> dict[str, object]:
    """Evalua varias imagenes y devuelve resultados y errores por archivo."""
    if not images:
        raise _error(422, "no se recibio ninguna imagen", 2)
    if len(images) > MAX_BATCH_FILES:
        raise _error(422, f"maximo {MAX_BATCH_FILES} imagenes por lote", 2)
    config = _config_with_tau(tau)

    results: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    for upload in images:
        try:
            record = await _evaluate_upload(upload, config)
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            errors.append(
                {
                    "filename": upload.filename,
                    "error": detail.get("error", str(exc.detail)),
                    "code": detail.get("code", exc.status_code),
                }
            )
            continue
        results.append({"filename": upload.filename, **record})
    return {"results": results, "errors": errors, "threshold": config.threshold}
