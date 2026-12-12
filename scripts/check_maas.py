"""Verificación de conectividad del respaldo externo MaaS (TST-02).

Comprueba que el Space de Hugging Face responde (HTTP 200) y, opcionalmente,
ejecuta una inferencia contra `/predict_image` extrayendo un score en [0, 1]
**sin descargar pesos del modelo local**.

Uso:

    uv run python scripts/check_maas.py                    # solo conectividad (HTTP 200)
    uv run python scripts/check_maas.py --image foto.png   # conectividad + score en [0,1]

El Space usa ZeroGPU; la inferencia puede requerir `HF_TOKEN` para usar la cuota
propia del usuario. Sin `--image` no se contacta ninguna fuente externa más allá
del endpoint `/gradio_api/info` (público).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.request
from pathlib import Path

from deteccion_imagenes_antifraude import inference

_VERDICT_RE = re.compile(r"Verdict:\s*(\w+)", re.IGNORECASE)
_CONFIDENCE_RE = re.compile(r"Confidence:\**\s*([\d.]+)\s*%", re.IGNORECASE)


def _info_url() -> str:
    host = inference.EXTERNAL_SPACE_NAME.replace("/", "-")
    return f"https://{host}.hf.space/gradio_api/info"


def check_connectivity() -> bool:
    url = _info_url()
    request = urllib.request.Request(url, headers={"User-Agent": "deteccion-antifraude/0.1"})
    with urllib.request.urlopen(request, timeout=20) as response:
        status = response.status
    print(f"[OK] HTTP {status} — {url}")
    return status == 200


def extract_score(image_path: str, token: str | None) -> float:
    from gradio_client import Client, handle_file

    client = Client(inference.EXTERNAL_SPACE_NAME, token=token)
    raw = str(client.predict(handle_file(str(image_path)), api_name=inference.EXTERNAL_API_NAME))
    verdict = _VERDICT_RE.search(raw)
    confidence = _CONFIDENCE_RE.search(raw)
    if verdict is None or confidence is None:
        raise RuntimeError(f"respuesta inesperada del Space: {raw!r}")
    label = verdict.group(1).upper()
    conf = float(confidence.group(1)) / 100.0
    fake = conf if label == "FAKE" else 1.0 - conf
    print(f"[OK] Verdict={label} Confidence={confidence.group(1)}% -> fake_score={fake:.4f}")
    return fake


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="imagen de prueba para extraer score (opcional)")
    args = parser.parse_args()

    if not check_connectivity():
        print("[FAIL] no se pudo contactar el Space (esperado HTTP 200)", file=sys.stderr)
        return 1

    if args.image:
        image_path = Path(args.image)
        if not image_path.is_file():
            print(f"[FAIL] imagen inexistente: {args.image}", file=sys.stderr)
            return 2
        token = os.getenv("HF_TOKEN")
        score = extract_score(str(image_path), token)
        if not 0.0 <= score <= 1.0:
            print("[FAIL] score fuera de [0, 1]", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
