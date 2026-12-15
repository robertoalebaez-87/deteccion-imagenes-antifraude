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
import sys
import urllib.request
from pathlib import Path

from deteccion_imagenes_antifraude import maas


def _info_url() -> str:
    host = maas.EXTERNAL_SPACE_NAME.replace("/", "-")
    return f"https://{host}.hf.space/gradio_api/info"


def check_connectivity() -> bool:
    url = _info_url()
    request = urllib.request.Request(url, headers={"User-Agent": "deteccion-antifraude/0.1"})
    with urllib.request.urlopen(request, timeout=20) as response:
        status = response.status
    print(f"[OK] HTTP {status} — {url}")
    return status == 200


def extract_score(image_path: str, token: str | None) -> float:
    remote = maas.MaasClient().predict(Path(image_path), token)
    fake = remote.probabilities[1]
    print(f"[OK] fake_score={fake:.4f} (source={remote.model_version})")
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
