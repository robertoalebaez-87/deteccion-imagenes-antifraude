# Conjunto de referencia para exactitud (SC-004)

El arnés [`scripts/evaluate_accuracy.py`](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/scripts/evaluate_accuracy.py) mide exactitud sobre un
manifiesto etiquetado. El objetivo del MVP es **≥ 90% de exactitud** (SC-004).

## Formato del manifiesto

Un archivo JSONL con una muestra por línea:

```json
{"path": "real/real-001.jpg", "label": "real"}
{"path": "fake/fake-001.png", "label": "fake"}
```

- `path`: ruta a la imagen (JPEG/PNG/WebP). Si es relativa, se resuelve contra la carpeta del
  manifiesto.
- `label`: `real` o `fake`.

## Requisitos del conjunto

- Al menos 100 imágenes balanceadas (idealmente 50/50) con etiquetas verificadas por una persona.
- Variedad de fuentes, resoluciones, compresiones e iluminación; incluir rostros y escenas.
- Las imágenes no se versionan: mantén el conjunto fuera del repositorio (por ejemplo en
  `data/raw/`, ignorado por Git) y versiona solo un manifiesto de ejemplo sin datos reales.
- No incluir datos personales reales sin consentimiento; para pruebas usar *fixtures* sintéticos.

## Ejecución

```bash
uv run python scripts/evaluate_accuracy.py --manifest ./data/raw/manifest.jsonl
uv run python scripts/evaluate_accuracy.py --manifest ./data/raw/manifest.jsonl --format json
```

Opciones: `--threshold`, `--confidence-floor`, `--min-accuracy` (default `0.90`).

## Salida y códigos

- Reporta total, exactitud, recall por clase, cantidad de resultados de baja confianza y
  desaciertos.
- Código `0` si la exactitud alcanza `--min-accuracy`; `1` si no; `2` ante error de entrada.

## Ingesta de un dataset externo

`scripts/import_dataset.py` (o `make import-dataset`) toma carpetas ya descargadas de
cualquier dataset Real/Fake, valida las imágenes, deduplica por SHA-256 y las deja en
`data/raw/Real` y `data/raw/Fake`, listas para `make dataset`. También escribe
`data/import_manifest.jsonl` con fuente, licencia, ruta original, hash, tamaño y formato.

```bash
# Ejemplo con CIFAKE (descárgalo antes desde Kaggle/Hugging Face y respeta su licencia)
make import-dataset \
  REAL="C:/datasets/CIFAKE/train/REAL" \
  FAKE="C:/datasets/CIFAKE/train/FAKE" \
  SOURCE=cifake IMPORT_ARGS="--license 'CC BY-NC-SA 4.0' --limit 500"

make dataset   # estandariza y divide en val/test
```

- `--real-dir` / `--fake-dir` aceptan varias carpetas.
- `--limit` acota por clase; `--dry-run` simula sin copiar.
- El script **no descarga**: cada dataset tiene su licencia y su forma de acceso.
- Las imágenes y el manifiesto de importación no se versionan (van a `data/`, ignorado
  por Git).
