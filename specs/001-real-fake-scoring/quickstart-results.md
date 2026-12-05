# Resultados de validación — Quickstart

**Fecha**: 2026-12-04

**Entorno**: Windows, CPU (sin GPU), Python 3.13 con `uv`, modelo
`king1oo1/deepfake-model` desde caché local (`HF_HUB_OFFLINE=1`). Imágenes sintéticas generadas con
Pillow (sin datos reales) en un directorio temporal fuera del repositorio.

## Escenarios

| # | Escenario | Resultado | Evidencia |
|---|-----------|:---------:|-----------|
| 1 | Evaluación local (camino feliz) | ✅ | Código `0`; salida con `Veredicto: REAL`, `Score: 0.033`, `Fuente: local`, `Registro: .deteccion/audit.jsonl#1` |
| 2 | Salida estructurada válida | ✅ | JSON con los 10 campos del esquema (`result.schema.json`) |
| 3 | Entrada inválida | ✅ | Imagen inexistente → código `2`, error claro, sin resultado |
| 4 | Umbral configurable | ✅ | `--threshold 0.8` → `Umbral: 0.80`, recomendación coherente |
| 5 | Respaldo externo indicado | ⚠️ | No ejecutado manualmente (requiere `HF_TOKEN` y red). Cubierto por pruebas automatizadas con dobles: `tests/integration/test_fallback.py` verifican `source == "external"` con `--allow-external` y código `3` sin él, sin contacto externo |
| 6 | Reconstrucción auditable | ✅ | Script PowerShell imprime `registro auditable OK`; 10 campos y `score ∈ [0,1]` |
| 7 | Sin acciones irreversibles | ✅ | Hash de entrada idéntico antes/después; solo se agregó una línea al registro |

## Hallazgos corregidos

- El script del escenario 6 usaba `-ne` para comparar arreglos y fallaba en PowerShell 5.1; se
  reemplazó por `Compare-Object` en `quickstart.md`.
- Redirigir stdout con `>` en PowerShell 5.1 produce UTF-16 (con BOM); al validar el JSON debe leerse
  con esa codificación. No afecta la salida del programa.
- El arnés de exactitud ahora tolera BOM en el manifiesto (`utf-8-sig`), porque PowerShell lo agrega
  al usar `Set-Content -Encoding UTF8`.

## Calidad del proyecto

- `ruff check .` → sin hallazgos.
- `ruff format --check .` → sin cambios pendientes.
- `pytest` → 34 pruebas aprobadas.
- `Makefile`: `make check` (lint + formato + pruebas) equivalente ejecutado con `uv` en Windows.

## Artefactos de evaluación

- **Exactitud (SC-004)**: `scripts/evaluate_accuracy.py` ejecutado sobre un manifiesto sintético de
  2 muestras (validación del mecanismo): `accuracy = 0.5`, código `1` por estar bajo
  `--min-accuracy 0.90`. El conjunto de referencia real se documenta en
  [`docs/dataset-referencia.md`](../../docs/dataset-referencia.md) y está pendiente de curaduría.
- **Benchmark (SC-001/SC-007)**: `scripts/benchmark.py --iterations 5` con imagen 1024×1024 →
  media `0.487 s`, mediana `0.483 s`, P95 `0.539 s`, capacidad diaria estimada `160298`,
  `within_target = true` (objetivo < 15 s e ≥ 100/día).
