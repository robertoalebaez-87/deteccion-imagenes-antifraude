"""Servicio de analisis: orquesta inferencia, evidencia y creacion de caso."""

from __future__ import annotations

import hashlib
import io
import logging
import secrets
import tempfile
import threading
import time
import warnings
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError

from ..cases import case_id, explain_priority, priority_for
from ..config import load_config
from ..domain.clock import to_iso, utc_now
from ..domain.enums import CaseResult, CaseStatus, EvidenceSource, RiskLevel, Role
from ..domain.errors import ConflictError, ValidationError
from ..domain.models import Case, User
from ..domain.permissions import can_be_responsible
from ..entities import Configuration, EvaluationOutcome
from ..explain import build_case_explanation
from ..heatmap import summarize_activation
from ..inference import evaluate_and_audit, saliency_overlay
from ..inference import warm_up as warm_up_model
from ..infrastructure.storage import CaseStorage
from ..perceptual import perceptual_hash
from ..repositories.case_repository import CaseRepository
from ..repositories.user_repository import UserRepository
from ..settings import Settings
from .case_service import CaseService
from .detection_service import DetectionService
from .forensics_service import analyze_forensics
from .metadata_service import analyze_metadata
from .watchlist_service import WatchlistService, watchlist_signal

_LOGGER = logging.getLogger(__name__)

_ALLOWED_TYPES = frozenset({"image/jpeg", "image/png", "image/webp", "image/jpg"})
_ALLOWED_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp"})
# Tope de pixeles: una imagen pequena comprimida puede expandirse a cientos de
# MB en memoria (bomba de descompresion). El limite de bytes no basta.
_MAX_PIXELS = 40_000_000

Evaluator = Callable[[Path, Configuration], EvaluationOutcome]
Saliency = Callable[[Path], str | None]


class AnalysisService:
    """Ejecuta un analisis completo y deja trazabilidad desde el primer segundo."""

    def __init__(
        self,
        *,
        settings: Settings,
        cases: CaseService,
        case_repository: CaseRepository,
        users: UserRepository,
        storage: CaseStorage,
        detection: DetectionService | None = None,
        evaluator: Evaluator | None = None,
        saliency: Saliency | None = None,
        metadata_analyzer: Callable[[Path], dict[str, Any]] = analyze_metadata,
        forensics_analyzer: Callable[[Path], dict[str, Any]] = analyze_forensics,
        watchlist: WatchlistService | None = None,
        config_loader: Callable[[], Configuration] = load_config,
    ) -> None:
        self._settings = settings
        self._cases = cases
        self._case_repository = case_repository
        self._users = users
        self._storage = storage
        self._detection = detection or DetectionService()
        self._evaluator = evaluator or evaluate_and_audit
        self._saliency = saliency or saliency_overlay
        self._metadata_analyzer = metadata_analyzer
        self._forensics_analyzer = forensics_analyzer
        self._watchlist = watchlist
        self._config_loader = config_loader

    def warm_up(self) -> None:
        """Precarga el modelo local en segundo plano si se usa el motor real.

        No hace nada cuando las pruebas inyectan un evaluador o una saliencia
        dobles: evita cargar TensorFlow/PyTorch y el modelo real en la suite.
        """
        if self._evaluator is not evaluate_and_audit or self._saliency is not saliency_overlay:
            return
        threading.Thread(
            target=_warm_up_quietly,
            name="antifraude-warmup",
            daemon=True,
        ).start()

    def analyze(
        self,
        *,
        payload: bytes,
        filename: str,
        content_type: str,
        actor: User,
        assigned_to: str | None = None,
        tau: float | None = None,
        evidence_source: EvidenceSource = EvidenceSource.LOCAL,
        source_url: str | None = None,
        downloaded_at: datetime | None = None,
        confirm_duplicate: bool = False,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Valida, evalua, persiste evidencia y crea el caso asignado.

        El SHA-256 se calcula antes de invocar al modelo: si la evidencia ya
        existe y el usuario no confirmo explicitamente, se rechaza el alta.
        """
        suffix = self._validate(filename, content_type, payload)
        responsible = self._resolve_responsible(assigned_to, actor)
        image_hash = hashlib.sha256(payload).hexdigest()
        phash = _perceptual_hash(payload)
        watchlist_matches = (
            self._watchlist.check(
                image_hash=image_hash,
                perceptual_hash=phash,
                source_url=source_url,
                emails=[actor.email, responsible.email],
            )
            if self._watchlist is not None
            else []
        )
        if not confirm_duplicate:
            self._ensure_not_duplicate(image_hash)
        config = self._config_loader()
        if tau is not None:
            if not 0.0 <= tau <= 1.0:
                raise ValidationError("tau debe estar en [0, 1]")
            config = replace(config, threshold=tau)

        started = time.perf_counter()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temporary:
            temporary.write(payload)
            temp_path = Path(temporary.name)
        try:
            # La saliencia corre primero: su pasada con gradiente deja la
            # prediccion lista para que el evaluador no repita el forward.
            heatmap = self._saliency(temp_path)
            outcome = self._evaluator(temp_path, config)
            evaluation = outcome.evaluation
            if evaluation.source != "local":
                heatmap = None
            metadata = self._metadata_analyzer(temp_path)
            forensics = self._forensics_analyzer(temp_path)
            detections = self._detection.evaluate(
                image_path=temp_path,
                evaluation=evaluation,
                metadata=metadata,
                forensics=forensics,
            )
            if watchlist_matches:
                detections["watchlist"] = watchlist_signal(watchlist_matches)
            explanation = build_case_explanation(
                evaluation,
                metadata=metadata,
                detections=detections,
                forensics=forensics,
                has_saliency=heatmap is not None,
            )
            explanation["priority"] = explain_priority(
                evaluation.score, evaluation.threshold, evaluation.low_confidence
            )
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            record = evaluation.as_record()
            base_id = case_id(record, outcome.audit_line)
            resolved_id = self._unique_case_id(base_id)
            original_path, heatmap_path = self._storage.save(
                resolved_id,
                payload,
                suffix=suffix,
                heatmap_data_url=heatmap,
            )
            risk = RiskLevel(
                priority_for(evaluation.score, evaluation.threshold, evaluation.low_confidence)
            )
            width = int(metadata.get("width") or 0)
            height = int(metadata.get("height") or 0)
            case = Case(
                id=resolved_id,
                created_at=evaluation.created_at,
                updated_at=utc_now(),
                status=CaseStatus.IN_REVIEW,
                risk_level=risk,
                result=CaseResult(evaluation.label),
                score=evaluation.score,
                threshold=evaluation.threshold,
                image_hash=evaluation.image_hash,
                image_filename=_display_name(filename),
                image_format=str(metadata.get("format") or _format_from_suffix(suffix)),
                image_size_bytes=len(payload),
                image_width=width,
                image_height=height,
                model_version=evaluation.model_version,
                source=evaluation.source,
                low_confidence=evaluation.low_confidence,
                recommendation=evaluation.recommendation,
                audit_line=outcome.audit_line,
                retention_days=evaluation.retention_days,
                created_by=actor.email,
                created_by_name=actor.full_name,
                assigned_to=responsible.email,
                assigned_to_name=responsible.full_name,
                assigned_at=utc_now(),
                latency_ms=latency_ms,
                evidence_source=evidence_source,
                source_url=source_url if evidence_source is EvidenceSource.URL else None,
                downloaded_at=(downloaded_at if evidence_source is EvidenceSource.URL else None),
                perceptual_hash=phash,
                metadata=metadata,
                detections=detections,
                explanation=explanation,
                original_path=original_path,
                heatmap_path=heatmap_path,
            )
            try:
                created = self._cases.create(case)
            except Exception:
                self._storage.delete(resolved_id)
                raise
            if watchlist_matches:
                try:
                    self._watchlist.record_hits(resolved_id, watchlist_matches)
                except Exception:
                    _LOGGER.exception("No se pudieron registrar las coincidencias de vigilancia")
            return {
                "case": created.as_detail(),
                "record": {**record, "audit_line": outcome.audit_line, "case_id": resolved_id},
                "priority": risk.value,
                "explanation": explanation,
                "metadata": metadata,
                "detections": detections,
                "forensics": forensics,
                "latency_ms": latency_ms,
                "image_url": f"/api/cases/{resolved_id}/image",
                "heatmap_url": f"/api/cases/{resolved_id}/heatmap" if heatmap_path else None,
            }
        finally:
            temp_path.unlink(missing_ok=True)

    def _validate(self, filename: str, content_type: str, payload: bytes) -> str:
        suffix = Path(filename or "").suffix.lower()
        if suffix not in _ALLOWED_SUFFIXES:
            raise ValidationError("formato no soportado: usa JPEG, PNG o WebP")
        if (content_type or "").lower() not in _ALLOWED_TYPES:
            raise ValidationError("tipo de contenido no soportado: usa JPEG, PNG o WebP")
        if not payload:
            raise ValidationError("el archivo esta vacio")
        if len(payload) > self._settings.max_upload_bytes:
            limit_mb = self._settings.max_upload_bytes // (1024 * 1024)
            raise ValidationError(f"la imagen supera el limite de {limit_mb} MB")
        _ensure_reasonable_pixels(payload)
        return ".jpg" if suffix == ".jpeg" else suffix

    def activation_summary(self, case: Case) -> dict[str, Any]:
        """Regiones y concentracion del mapa de calor ya almacenado.

        Solo describe la activacion del modelo para priorizar la revision: no
        emite conclusiones forenses.
        """
        payload = self._storage.read(case.heatmap_path)
        if not payload:
            return {"available": False}
        try:
            with Image.open(io.BytesIO(payload)) as image:
                rgba = np.asarray(image.convert("RGBA"))
        except Exception:
            return {"available": False}
        return summarize_activation(rgba)

    def _ensure_not_duplicate(self, image_hash: str) -> None:
        """Bloquea el alta si el SHA-256 ya existe, salvo confirmacion explicita."""
        duplicate = self._case_repository.find_by_hash(image_hash)
        if duplicate is None:
            return
        matches = self._case_repository.count_by_hash(image_hash)
        raise ConflictError(
            "ya existe un caso con la misma evidencia (SHA-256); confirma para crear otro caso",
            details={
                "duplicate": {
                    "case_id": duplicate.id,
                    "created_at": to_iso(duplicate.created_at),
                    "assigned_to": duplicate.assigned_to,
                    "assigned_to_name": duplicate.assigned_to_name,
                    "result": duplicate.result.value,
                    "result_label": duplicate.result.label,
                    "status": duplicate.status.value,
                    "status_label": duplicate.status.label,
                },
                "matches": matches,
            },
        )

    def _resolve_responsible(self, assigned_to: str | None, actor: User) -> User:
        """Resuelve el responsable obligatorio del caso recien analizado.

        Soporte TI solo puede asignar casos a analistas; el resto de roles que
        crean casos (administracion y supervision) no pueden dejar el caso en
        manos de un auditor ni de soporte, que no revisan casos.
        """
        email = (assigned_to or "").strip().lower()
        if not email:
            raise ValidationError("debes asignar un responsable antes de crear el caso")
        target = self._users.get_by_email(email)
        if target is None or not target.is_active:
            raise ValidationError("el responsable asignado no existe o esta inactivo")
        if not can_be_responsible(actor.role, target.role):
            if actor.role is Role.SUPPORT:
                raise ValidationError("soporte TI solo puede asignar casos a analistas")
            raise ValidationError(
                f"el rol {target.role.label.lower()} no puede ser responsable de un caso"
            )
        return target

    def _unique_case_id(self, base: str) -> str:
        if not self._case_repository.exists(base):
            return base
        for attempt in range(2, 100):
            candidate = f"{base}-R{attempt}"
            if not self._case_repository.exists(candidate):
                return candidate
        return f"{base}-{secrets.token_hex(2).upper()}"


def _warm_up_quietly() -> None:
    """Precalienta el modelo sin tumbar el hilo si el entorno no lo permite."""
    try:
        warm_up_model()
    except Exception:
        return


def _ensure_reasonable_pixels(payload: bytes) -> None:
    """Rechaza imagenes cuya expansion en memoria seria desproporcionada."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(payload)) as image:
                width, height = image.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("la imagen no se pudo leer: formato invalido") from exc
    if width * height > _MAX_PIXELS:
        megapixels = _MAX_PIXELS // 1_000_000
        raise ValidationError(f"la imagen supera el limite de {megapixels} megapixeles")


def _perceptual_hash(payload: bytes) -> str | None:
    """Huella perceptual de la evidencia; su fallo nunca bloquea el caso."""
    try:
        with Image.open(io.BytesIO(payload)) as image:
            return perceptual_hash(image)
    except Exception:
        return None


def _display_name(filename: str) -> str:
    name = Path(filename or "imagen").name
    cleaned = "".join(char for char in name if char.isprintable())[:160]
    return cleaned or "imagen"


def _format_from_suffix(suffix: str) -> str:
    return {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}.get(
        suffix, "desconocido"
    )
