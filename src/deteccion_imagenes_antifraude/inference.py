"""Orquestacion de inferencia local-first con respaldo externo opt-in."""

from __future__ import annotations

import contextlib
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .audit import analyze_image, append_record
from .entities import Configuration, Evaluation, EvaluationOutcome, Source
from .errors import SourcesUnavailableError
from .scoring import score_from_probabilities, softmax

LOCAL_MODEL_NAME = "king1oo1/deepfake-model"
EXTERNAL_SPACE_NAME = "shoaibliaq/deepfake-detector-api-v2"
EXTERNAL_API_NAME = "/predict_image"

_VERDICT_RE = re.compile(r"Verdict:\s*(\w+)", re.IGNORECASE)
_CONFIDENCE_RE = re.compile(r"Confidence:\**\s*([\d.]+)\s*%", re.IGNORECASE)

_LOCAL_CACHE: tuple[object, object] | None = None

LocalPredictor = Callable[[Path], "Prediction"]
ExternalPredictor = Callable[[Path, str], "Prediction"]


@dataclass(frozen=True, slots=True)
class Prediction:
    """Prediccion cruda de una fuente de inferencia."""

    probabilities: tuple[float, ...]
    id2label: Mapping[int, str]
    model_version: str
    source: Source


def _model_version(model: object) -> str:
    config = getattr(model, "config", None)
    commit = getattr(config, "_commit_hash", None)
    return f"{LOCAL_MODEL_NAME}@{commit}" if commit else LOCAL_MODEL_NAME


def _load_local_model() -> tuple[object, object]:
    global _LOCAL_CACHE
    if _LOCAL_CACHE is None:
        from transformers import AutoImageProcessor, AutoModelForImageClassification

        processor = AutoImageProcessor.from_pretrained(LOCAL_MODEL_NAME)
        model = AutoModelForImageClassification.from_pretrained(LOCAL_MODEL_NAME)
        model.eval()
        _LOCAL_CACHE = (processor, model)
    return _LOCAL_CACHE


def _predict_local(image_path: Path) -> Prediction:
    import torch
    from PIL import Image

    processor, model = _load_local_model()
    with Image.open(image_path) as image:
        rgb = image.convert("RGB")
    inputs = processor(images=rgb, return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits[0].tolist()
    id2label = {int(key): str(value) for key, value in model.config.id2label.items()}
    return Prediction(tuple(softmax(logits)), id2label, _model_version(model), "local")


def _predict_external(image_path: Path, token: str) -> Prediction:
    from gradio_client import Client, handle_file

    client = Client(EXTERNAL_SPACE_NAME, token=token)
    raw = str(client.predict(handle_file(str(image_path)), api_name=EXTERNAL_API_NAME))
    verdict_match = _VERDICT_RE.search(raw)
    confidence_match = _CONFIDENCE_RE.search(raw)
    if verdict_match is None or confidence_match is None:
        raise SourcesUnavailableError("respuesta inesperada del respaldo externo")
    verdict = verdict_match.group(1).upper()
    confidence = float(confidence_match.group(1)) / 100.0
    fake = confidence if verdict == "FAKE" else 1.0 - confidence
    probabilities = (1.0 - fake, fake)
    return Prediction(probabilities, {0: "real", 1: "fake"}, EXTERNAL_SPACE_NAME, "external")


def _run_external(
    image_path: Path,
    config: Configuration,
    external_predictor: ExternalPredictor | None,
    local_error: Exception,
) -> Prediction:
    if not config.external_fallback:
        raise SourcesUnavailableError(
            "modelo local no disponible y respaldo externo deshabilitado"
        ) from local_error
    token = os.getenv(config.hf_token_env)
    if not token:
        raise SourcesUnavailableError(
            f"respaldo externo habilitado pero falta {config.hf_token_env}"
        ) from local_error
    external = external_predictor or _predict_external
    try:
        return external(image_path, token)
    except SourcesUnavailableError:
        raise
    except Exception as external_error:
        raise SourcesUnavailableError("ninguna fuente de inferencia disponible") from external_error


def _run_prediction(
    image_path: Path,
    config: Configuration,
    local_predictor: LocalPredictor | None,
    external_predictor: ExternalPredictor | None,
) -> Prediction:
    local = local_predictor or _predict_local
    try:
        return local(image_path)
    except Exception as local_error:
        return _run_external(image_path, config, external_predictor, local_error)


def evaluate_image(
    image_path: Path,
    config: Configuration,
    *,
    local_predictor: LocalPredictor | None = None,
    external_predictor: ExternalPredictor | None = None,
) -> Evaluation:
    """Evalua una imagen y construye el resultado auditable (sin persistir)."""
    analyzed = analyze_image(Path(image_path))
    prediction = _run_prediction(Path(image_path), config, local_predictor, external_predictor)
    scoring = score_from_probabilities(
        prediction.probabilities,
        prediction.id2label,
        threshold=config.threshold,
        confidence_floor=config.confidence_floor,
    )
    return Evaluation(
        image_hash=analyzed.image_hash,
        label=scoring.label,
        score=scoring.score,
        model_version=prediction.model_version,
        threshold=config.threshold,
        source=prediction.source,
        low_confidence=scoring.low_confidence,
        recommendation=scoring.recommendation,
        created_at=datetime.now(UTC),
        retention_days=config.retention_days,
    )


def evaluate_and_audit(
    image_path: Path,
    config: Configuration,
    *,
    local_predictor: LocalPredictor | None = None,
    external_predictor: ExternalPredictor | None = None,
) -> EvaluationOutcome:
    """Evalua, persiste el registro auditable y devuelve el resultado."""
    evaluation = evaluate_image(
        image_path,
        config,
        local_predictor=local_predictor,
        external_predictor=external_predictor,
    )
    audit_line = append_record(Path(config.audit_path), evaluation)
    return EvaluationOutcome(evaluation=evaluation, audit_line=audit_line)


def saliency_overlay(image_path: Path) -> str | None:
    """PNG data-URL con las zonas que mas pesan en la clase dominante del modelo.

    Usa el gradiente de la clase ganadora respecto a los pixeles de entrada.
    Devuelve None si el modelo local no esta disponible o algo falla: nunca
    interrumpe una evaluacion.
    """
    try:
        import base64
        import io

        import numpy as np
        import torch
        from PIL import Image

        processor, model = _load_local_model()
        with Image.open(image_path) as image:
            rgb = image.convert("RGB")

        inputs = processor(images=rgb, return_tensors="pt")
        pixels = inputs["pixel_values"].detach().requires_grad_(True)
        inputs["pixel_values"] = pixels

        model.zero_grad(set_to_none=True)
        with torch.enable_grad():
            logits = model(**inputs).logits[0]
            target = int(torch.argmax(logits))
            logits[target].backward()

        grads = pixels.grad
        if grads is None:
            return None
        heat = grads[0].abs().sum(dim=0)
        maximum = float(heat.max())
        if maximum <= 0.0:
            return None
        heat = (heat / maximum).detach().cpu().numpy()

        heat_img = Image.fromarray((heat * 255).astype("uint8"), mode="L")
        heat_img = heat_img.resize(rgb.size, Image.Resampling.BILINEAR)

        width, height = rgb.size
        alpha = (np.asarray(heat_img, dtype=np.uint8).astype(np.float32) * 0.75).astype("uint8")
        tint = np.zeros((height, width, 4), dtype=np.uint8)
        tint[..., 0] = 157
        tint[..., 1] = 28
        tint[..., 2] = 37
        tint[..., 3] = alpha
        overlay = Image.alpha_composite(rgb.convert("RGBA"), Image.fromarray(tint, "RGBA"))

        if overlay.width > 1024:
            ratio = 1024 / overlay.width
            overlay = overlay.resize((1024, max(1, round(overlay.height * ratio))))
        buffer = io.BytesIO()
        overlay.save(buffer, format="PNG", optimize=True)
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return f"data:image/png;base64,{encoded}"
    except Exception:
        return None
    finally:
        _release_gradients()


def _release_gradients() -> None:
    """Libera los gradientes del modelo cacheado tras un mapa de saliencia."""
    if _LOCAL_CACHE is None:
        return
    with contextlib.suppress(Exception):
        _LOCAL_CACHE[1].zero_grad(set_to_none=True)
