"""Ejecucion en segundo plano de lotes de analisis."""

from __future__ import annotations

import logging
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..domain.clock import to_iso, utc_now
from ..domain.enums import Role
from ..domain.errors import NotFoundError, PermissionDeniedError, PlatformError, ValidationError
from ..domain.models import User
from ..repositories.analysis_job_repository import AnalysisJob, AnalysisJobRepository
from .analysis_service import AnalysisService

_LOGGER = logging.getLogger(__name__)
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis-job")


@dataclass(frozen=True, slots=True)
class PendingUpload:
    """Archivo ya guardado en disco, pendiente de analizar."""

    filename: str
    content_type: str
    path: Path


class AnalysisJobService:
    """Crea el lote, lo ejecuta en un hilo y expone su progreso."""

    def __init__(self, jobs: AnalysisJobRepository, analysis: AnalysisService) -> None:
        self._jobs = jobs
        self._analysis = analysis

    def recover_interrupted(self) -> int:
        """Marca como fallidos los lotes que un reinicio dejo a medias."""
        recovered = 0
        now = utc_now()
        for job in self._jobs.unfinished():
            shutil.rmtree(job.work_dir, ignore_errors=True)
            self._jobs.update(
                job.id,
                status="failed",
                error="interrumpido por reinicio del servicio",
                updated_at=to_iso(now),
            )
            recovered += 1
        return recovered

    def start(
        self,
        uploads: list[PendingUpload],
        *,
        work_dir: Path,
        actor: User,
        assigned_to: str | None,
        tau: float | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> AnalysisJob:
        """Registra el lote y lo encola en el ejecutor de un hilo."""
        if not uploads:
            raise ValidationError("no se recibio ninguna imagen")
        now = utc_now()
        job_id = f"job_{secrets.token_hex(10)}"
        job = self._jobs.create(
            job_id=job_id,
            total=len(uploads),
            created_by=actor.email,
            work_dir=str(work_dir),
            now=now,
        )
        self._jobs.add_items(job_id, [item.filename for item in uploads], now)
        _EXECUTOR.submit(
            self._run,
            job_id,
            uploads,
            work_dir,
            actor,
            assigned_to,
            tau,
            ip_address,
            user_agent,
        )
        return job

    def status(self, job_id: str, actor: User) -> dict[str, Any]:
        """Estado y resultados parciales; solo el creador o administracion."""
        job = self._jobs.get(job_id)
        if job is None:
            raise NotFoundError(f"lote no encontrado: {job_id}")
        if job.created_by != actor.email and actor.role is not Role.ADMIN:
            raise PermissionDeniedError("solo el creador del lote puede consultarlo")
        return {**job.as_dict(), "items": [item.as_dict() for item in self._jobs.items(job_id)]}

    def _run(
        self,
        job_id: str,
        uploads: list[PendingUpload],
        work_dir: Path,
        actor: User,
        assigned_to: str | None,
        tau: float | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        processed = succeeded = failed = 0
        self._jobs.update(job_id, status="running", updated_at=to_iso(utc_now()))
        try:
            items = self._jobs.items(job_id)
            for item, upload in zip(items, uploads, strict=True):
                processed += 1
                try:
                    result = self._analysis.analyze(
                        payload=upload.path.read_bytes(),
                        filename=upload.filename,
                        content_type=upload.content_type,
                        actor=actor,
                        assigned_to=assigned_to,
                        tau=tau,
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )
                except PlatformError as exc:
                    failed += 1
                    self._jobs.update_item(
                        item.id,
                        status="error",
                        error=exc.message,
                        code=exc.code,
                        now=utc_now(),
                    )
                except Exception:
                    failed += 1
                    _LOGGER.exception("Fallo inesperado en el lote %s", job_id)
                    self._jobs.update_item(
                        item.id,
                        status="error",
                        error="fallo inesperado durante el analisis",
                        code=5,
                        now=utc_now(),
                    )
                else:
                    succeeded += 1
                    self._jobs.update_item(
                        item.id,
                        status="ok",
                        result=result,
                        now=utc_now(),
                    )
                self._jobs.update(
                    job_id,
                    processed=processed,
                    succeeded=succeeded,
                    failed=failed,
                    updated_at=to_iso(utc_now()),
                )
            self._jobs.update(job_id, status="completed", updated_at=to_iso(utc_now()))
        except Exception as exc:  # pragma: no cover - defensa del worker
            _LOGGER.exception("Lote %s abortado", job_id)
            self._jobs.update(
                job_id,
                status="failed",
                error=str(exc)[:300],
                updated_at=to_iso(utc_now()),
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
