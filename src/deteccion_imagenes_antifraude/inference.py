"""Orquestacion de inferencia local-first con respaldo externo opt-in."""

from __future__ import annotations

import contextlib
import os
import re
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .audit import analyze_image, append_record
from .entities import Configuration, Evaluation, EvaluationOutcome, Source
from .errors import SourcesUnavailableError
from .heatmap import colorize_saliency
from .scoring import score_from_probabilities, softmax

LOCAL_MODEL_NAME = "king1oo1/deepfake-model"
#: Revision fijada para que el mismo binario produzca el mismo score.
DEFAULT_MODEL_REVISION = "d0bb73205003d6b4c5a312d071e12304ef819111"
EXTERNAL_SPACE_NAME = "shoaibliaq/deepfake-detector-api-v2"
EXTERNAL_API_NAME = "/predict_image"

_model_revision = DEFAULT_MODEL_REVISION


def configure_model_revision(revision: str | None) -> None:
    """Fija la revision del modelo usada por las siguientes cargas."""
    global _model_revision
    _model_revision = (revision or "").strip() or DEFAULT_MODEL_REVISION


def model_revision() -> str:
    """Devuelve la revision configurada (util para pruebas y trazabilidad)."""
    return _model_revision


_VERDICT_RE = re.compile(r"Verdict:\s*(\w+)", re.IGNORECASE)
_CONFIDENCE_RE = re.compile(r"Confidence:\**\s*([\d.]+)\s*%", re.IGNORECASE)

_LOCAL_CACHE: tuple[object, object] | None = None
_LOAD_LOCK = threading.Lock()
# Serializa el uso del modelo: Grad-CAM modifica gradientes compartidos.
_INFERENCE_LOCK = threading.RLock()

# Reutiliza la pasada con gradiente de Grad-CAM para la prediccion del caso.
_PREDICTION_CACHE: OrderedDict[tuple[str, int, int], Prediction] = OrderedDict()
_PREDICTION_LOCK = threading.Lock()
_PREDICTION_CACHE_MAX = 8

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
    """Carga el modelo una sola vez; segura ante hilos concurrentes."""
    global _LOCAL_CACHE
    with _LOAD_LOCK:
        if _LOCAL_CACHE is None:
            from transformers import AutoImageProcessor, AutoModelForImageClassification

            processor = AutoImageProcessor.from_pretrained(
                LOCAL_MODEL_NAME, revision=_model_revision
            )
            model = AutoModelForImageClassification.from_pretrained(
                LOCAL_MODEL_NAME, revision=_model_revision
            )
            model.eval()
            _LOCAL_CACHE = (processor, model)
        return _LOCAL_CACHE


def warm_up() -> None:
    """Carga el modelo y hace una inferencia minima fuera de la ruta critica."""
    import torch
    from PIL import Image

    processor, model = _load_local_model()
    dummy = Image.new("RGB", (64, 64), (0, 0, 0))
    inputs = processor(images=dummy, return_tensors="pt")
    with _INFERENCE_LOCK, torch.inference_mode():
        model(**inputs)


def _prediction_key(image_path: Path) -> tuple[str, int, int] | None:
    """Identidad barata del archivo para no reutilizar una prediccion vieja."""
    try:
        stat = Path(image_path).stat()
    except OSError:
        return None
    return (str(Path(image_path).resolve()), stat.st_mtime_ns, stat.st_size)


def _remember_prediction(image_path: Path, prediction: Prediction) -> None:
    """Guarda la prediccion de la pasada de saliencia para reutilizarla."""
    key = _prediction_key(image_path)
    if key is None:
        return
    with _PREDICTION_LOCK:
        _PREDICTION_CACHE[key] = prediction
        _PREDICTION_CACHE.move_to_end(key)
        while len(_PREDICTION_CACHE) > _PREDICTION_CACHE_MAX:
            _PREDICTION_CACHE.popitem(last=False)


def _take_prediction(image_path: Path) -> Prediction | None:
    """Recupera (y consume) la prediccion cacheada para este archivo."""
    key = _prediction_key(image_path)
    if key is None:
        return None
    with _PREDICTION_LOCK:
        return _PREDICTION_CACHE.pop(key, None)


def _prediction_from_logits(model: object, logits: object) -> Prediction:
    """Construye la prediccion a partir de los logits ya calculados."""
    values = logits.detach().tolist()  # type: ignore[attr-defined]
    id2label = {
        int(key): str(value)
        for key, value in model.config.id2label.items()  # type: ignore[attr-defined]
    }
    return Prediction(tuple(softmax(values)), id2label, _model_version(model), "local")


def _predict_local(image_path: Path) -> Prediction:
    cached = _take_prediction(image_path)
    if cached is not None:
        return cached
    import torch
    from PIL import Image

    processor, model = _load_local_model()
    with Image.open(image_path) as image:
        rgb = image.convert("RGB")
    inputs = processor(images=rgb, return_tensors="pt")
    with _INFERENCE_LOCK, torch.inference_mode():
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

    Usa Grad-CAM sobre la ultima capa del encoder visual (activaciones
    ponderadas por el gradiente medio de la clase ganadora) y, si la
    arquitectura no lo permite, el gradiente de la clase respecto a los
    pixeles de entrada. Devuelve None si el modelo local no esta disponible o
    algo falla: nunca interrumpe una evaluacion.
    """
    try:
        return _gradcam_overlay(image_path) or _gradient_overlay(image_path)
    except Exception:
        return None
    finally:
        _release_gradients()


def _gradient_overlay(image_path: Path) -> str | None:
    """Respaldo: gradiente de la clase ganadora respecto a los pixeles."""
    try:
        import torch
        from PIL import Image

        processor, model = _load_local_model()
        with Image.open(image_path) as image:
            rgb = image.convert("RGB")

        inputs = processor(images=rgb, return_tensors="pt")
        pixels = inputs["pixel_values"].detach().requires_grad_(True)
        inputs["pixel_values"] = pixels

        with _INFERENCE_LOCK:
            model.zero_grad(set_to_none=True)
            with torch.enable_grad():
                logits = model(**inputs).logits[0]
                target = int(torch.argmax(logits))
                logits[target].backward()
            _remember_prediction(image_path, _prediction_from_logits(model, logits))

        grads = pixels.grad
        if grads is None:
            return None
        heat = grads[0].abs().sum(dim=0)
        if float(heat.max()) <= 0.0:
            return None

        return _heatmap_data_url(heat.detach().cpu().numpy(), rgb)
    except Exception:
        return None


def _gradcam_overlay(image_path: Path) -> str | None:
    """Grad-CAM sobre la ultima capa del encoder de la vision transformer."""
    import numpy as np
    import torch
    from PIL import Image

    processor, model = _load_local_model()
    with Image.open(image_path) as image:
        rgb = image.convert("RGB")

    layers = _encoder_layers(model)
    if not layers:
        return None
    captured: dict[str, torch.Tensor] = {}

    def capture(_module: object, _inputs: object, output: object) -> None:
        tensor = output if isinstance(output, torch.Tensor) else output[0]
        tensor.retain_grad()
        captured["activation"] = tensor

    handle = layers[-1].register_forward_hook(capture)
    try:
        inputs = processor(images=rgb, return_tensors="pt")
        with _INFERENCE_LOCK:
            model.zero_grad(set_to_none=True)
            with torch.enable_grad():
                logits = model(**inputs).logits[0]
                target = int(torch.argmax(logits))
                logits[target].backward()
            _remember_prediction(image_path, _prediction_from_logits(model, logits))
        activation = captured.get("activation")
        if activation is None or activation.grad is None:
            return None
        acts = activation[0].detach().float()
        grads = activation.grad[0].detach().float()
        if acts.ndim != 2 or acts.shape[0] < 4:
            return None
        weights = grads.mean(dim=0)
        cam = torch.relu((acts * weights).sum(dim=-1))
        tokens = int(cam.shape[0])
        grid = round(tokens**0.5)
        if grid * grid != tokens:
            # Algunos modelos anteponen el token CLS a los parches.
            rest = tokens - 1
            grid = round(rest**0.5)
            if rest <= 0 or grid * grid != rest:
                return None
            cam = cam[1:]
        if float(cam.max()) <= 0.0:
            return None
        heat = cam.reshape(grid, grid).detach().cpu().numpy()
    finally:
        handle.remove()

    return _heatmap_data_url(np.asarray(heat, dtype=np.float32), rgb)


def _heatmap_data_url(heat: object, rgb: object) -> str:
    """Interpola el calor, lo colorea y compone el PNG final.

    El lienzo se reduce a 1024 px de ancho antes de colorear y componer: el
    resultado es el mismo que escalar al final, pero evita procesar imagenes de
    decenas de megapixeles. La compresion usa un nivel rapido porque el PNG se
    guarda y se incrusta como data URL en la misma peticion.
    """
    import base64
    import io

    import numpy as np
    from PIL import Image

    rgb = rgb.convert("RGB")
    if rgb.width > 1024:
        ratio = 1024 / rgb.width
        rgb = rgb.resize(
            (1024, max(1, round(rgb.height * ratio))),
            Image.Resampling.LANCZOS,
        )
    heat_img = Image.fromarray(np.asarray(heat, dtype=np.float32), mode="F").resize(
        rgb.size, Image.Resampling.BILINEAR
    )
    tint = colorize_saliency(np.asarray(heat_img, dtype=np.float32))
    overlay = Image.alpha_composite(rgb.convert("RGBA"), Image.fromarray(tint, "RGBA"))
    buffer = io.BytesIO()
    overlay.save(buffer, format="PNG", compress_level=3)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _encoder_layers(model: object) -> list:
    """Localiza la lista de capas del encoder visual de forma generica."""
    for path in ("vision_model.encoder.layers", "vit.encoder.layer", "encoder.layers"):
        current: object = model
        for part in path.split("."):
            current = getattr(current, part, None)
            if current is None:
                break
        if current is not None:
            return list(current)
    return []


def _release_gradients() -> None:
    """Libera los gradientes del modelo cacheado tras un mapa de saliencia."""
    if _LOCAL_CACHE is None:
        return
    with contextlib.suppress(Exception):
        _LOCAL_CACHE[1].zero_grad(set_to_none=True)
