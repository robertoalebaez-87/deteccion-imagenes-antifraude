"""Recalcula el pHash de los casos existentes que no lo tienen.

Uso:
    uv run python scripts/backfill_phash.py [--dry-run]

Lee la evidencia original desde el almacenamiento del caso, calcula la huella
perceptual y la guarda. Es idempotente: solo procesa casos con pHash nulo.
"""

from __future__ import annotations

import argparse
import io

from PIL import Image

from deteccion_imagenes_antifraude.container import Container
from deteccion_imagenes_antifraude.perceptual import perceptual_hash


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Solo informa lo que haria")
    args = parser.parse_args(argv)

    container = Container.build()
    container.startup()
    pending = container.cases_repository.cases_without_perceptual_hash()
    if not pending:
        print("No hay casos pendientes de pHash.")
        return 0

    updated = 0
    skipped = 0
    for case_id, original_path in pending:
        payload = container.storage.read(original_path)
        if not payload:
            skipped += 1
            continue
        try:
            with Image.open(io.BytesIO(payload)) as image:
                digest = perceptual_hash(image)
        except Exception:
            skipped += 1
            continue
        if not args.dry_run:
            container.cases_repository.set_perceptual_hash(case_id, digest)
        updated += 1

    verb = "se actualizarian" if args.dry_run else "actualizados"
    print(f"Casos: {updated} {verb}, {skipped} omitidos (sin evidencia legible).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
