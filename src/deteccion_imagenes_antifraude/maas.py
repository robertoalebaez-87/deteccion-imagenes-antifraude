"""Cliente del respaldo externo MaaS (Space de Hugging Face).

Extrae el puntaje de riesgo en ``[0, 1]`` desde la nube usando ``gradio_client``,
sin descargar pesos locales y sin depender de ``torch``. Aplica un timeout
controlado para no bloquear la evaluacion cuando el Space no responde.
"""

from __future__ import annotations

import queue
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

EXTERNAL_SPACE_NAME = "shoaibliaqat/deepfake-detector-api-v2"
EXTERNAL_API_NAME = "/predict_image"
DEFAULT_TIMEOUT_SECONDS = 60.0

_VERDICT_RE = re.compile(r"Verdict:\s*(\w+)", re.IGNORECASE)
_CONFIDENCE_RE = re.compile(r"Confidence:\**\s*([\d.]+)\s*%", re.IGNORECASE)

RemoteCall = Callable[[Path, str | None], str]


class MaasTimeoutError(TimeoutError):
    """El Space externo no respondio dentro del tiempo permitido."""


@dataclass(frozen=True, slots=True)
class RemoteScore:
    """Puntaje del Space normalizado a ``[0, 1]``."""

    probabilities: tuple[float, float]
    model_version: str


def _invoke_gradio(image_path: Path, token: str | None) -> str:
    from gradio_client import Client, handle_file

    client = Client(EXTERNAL_SPACE_NAME, token=token)
    return str(client.predict(handle_file(str(image_path)), api_name=EXTERNAL_API_NAME))


def parse_response(raw: str) -> RemoteScore:
    """Convierte la respuesta Markdown del Space en un score ``[0, 1]``."""
    verdict = _VERDICT_RE.search(raw)
    confidence = _CONFIDENCE_RE.search(raw)
    if verdict is None or confidence is None:
        raise ValueError(f"respuesta inesperada del respaldo externo: {raw!r}")
    label = verdict.group(1).upper()
    confidence_value = float(confidence.group(1)) / 100.0
    fake = confidence_value if label == "FAKE" else 1.0 - confidence_value
    fake = min(max(fake, 0.0), 1.0)
    return RemoteScore(probabilities=(1.0 - fake, fake), model_version=EXTERNAL_SPACE_NAME)


class MaasClient:
    """Cliente del Space MaaS con timeout controlado y normalizacion ``[0, 1]``."""

    def __init__(
        self,
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        remote_call: RemoteCall = _invoke_gradio,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds debe ser mayor que 0")
        self._timeout = timeout_seconds
        self._remote_call = remote_call

    def predict(self, image_path: Path, token: str | None) -> RemoteScore:
        raw = self._call_with_timeout(image_path, token)
        return parse_response(raw)

    def _call_with_timeout(self, image_path: Path, token: str | None) -> str:
        result: queue.Queue[str | Exception] = queue.Queue(maxsize=1)

        def _run() -> None:
            try:
                result.put(self._remote_call(image_path, token))
            except Exception as exc:
                result.put(exc)

        thread = threading.Thread(target=_run, daemon=True, name="maas-remote")
        thread.start()
        try:
            outcome = result.get(timeout=self._timeout)
        except queue.Empty as exc:
            raise MaasTimeoutError(
                f"el Space {EXTERNAL_SPACE_NAME} no respondio en {self._timeout:.0f}s"
            ) from exc
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
