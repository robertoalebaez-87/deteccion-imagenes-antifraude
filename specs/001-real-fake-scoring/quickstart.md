# Quickstart — Validación end-to-end

Guía para comprobar que la funcionalidad cumple la spec. No incluye implementación; describe
comandos y resultados esperados.

## Prerrequisitos

- Python 3.13+ y `uv` instalados.
- Entorno sincronizado: `uv sync`.
- Imágenes de prueba locales (JPEG/PNG/WebP). No versionar imágenes reales.

## Setup

```bash
uv sync
uv run pre-commit install   # opcional, equivalente a make dev
```

## Escenario 1 — Evaluación local (camino feliz)

```bash
uv run python -m deteccion_imagenes_antifraude evaluate ./fixtures/real-01.jpg
```

**Esperado**: código de salida `0`; salida con `Veredicto`, `Score ∈ [0,1]`, `Modelo`, `Umbral`,
`Fuente: local` y línea `Registro:`.

## Escenario 2 — Salida estructurada válida

```bash
uv run python -m deteccion_imagenes_antifraude evaluate ./fixtures/fake-01.png --format json \
  > resultado.json
```

**Esperado**: `resultado.json` valida contra
[`contracts/result.schema.json`](./contracts/result.schema.json) y contiene los 10 campos de
`Evaluacion`.

## Escenario 3 — Entrada inválida

```bash
uv run python -m deteccion_imagenes_antifraude evaluate ./no-existe.jpg
```

**Esperado**: código de salida `2`, mensaje de error claro y **ningún** resultado emitido.

## Escenario 4 — Umbral configurable

```bash
uv run python -m deteccion_imagenes_antifraude evaluate ./fixtures/fake-01.png --threshold 0.8
```

**Esperado**: el campo `Umbral`/`threshold` refleja `0.8` y la recomendación cambia de forma
coherente para el mismo score.

## Escenario 5 — Respaldo externo indicado

Simular indisponibilidad del modelo local (p. ej. ruta de modelo inválida o doble de prueba) con
`HF_TOKEN` configurado y el respaldo habilitado explícitamente (`--allow-external`, opt-in):

```bash
uv run python -m deteccion_imagenes_antifraude evaluate ./fixtures/fake-01.png --format json --allow-external
```

**Esperado**: `source == "external"` y el resultado lo indica; el resto de campos se mantiene
conforme al esquema. Sin `--allow-external` (comportamiento por defecto), debe fallar con código
`3` y no contactar ninguna fuente externa.

## Escenario 6 — Reconstrucción auditable

```powershell
$rec = Get-Content .deteccion/audit.jsonl -Tail 1 | ConvertFrom-Json
$expected = @(
  "image_hash", "label", "score", "model_version", "threshold",
  "source", "low_confidence", "recommendation", "created_at", "retention_days"
)
if (Compare-Object $rec.PSObject.Properties.Name $expected) {
  throw "faltan campos en el registro"
}
if ($rec.score -lt 0 -or $rec.score -gt 1) { throw "score fuera de [0,1]" }
Write-Output ("registro auditable OK: " + $rec.image_hash.Substring(0, 12))
```

**Esperado**: imprime `registro auditable OK`; el registro contiene hash, modelo, umbral y
timestamp.

## Escenario 7 — Sin acciones irreversibles

Tras cualquier evaluación, verificar que el único efecto secundario es una línea nueva en
`audit.jsonl`. No debe existir borrado, bloqueo ni modificación de la imagen de entrada.

## Validación de calidad del proyecto

```bash
make lint
make format
make test
make check
```

**Esperado**: todo en verde (Ruff sin hallazgos, `pytest` sin fallos).

## Referencias

- Especificación: [spec.md](./spec.md)
- Modelo de datos: [data-model.md](./data-model.md)
- Contrato CLI: [contracts/cli.md](./contracts/cli.md)
- Esquema de salida: [contracts/result.schema.json](./contracts/result.schema.json)
