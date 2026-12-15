# Implementation Plan: Scoring Auditable Real/Fake

**Branch**: `001-real-fake-scoring` | **Date**: 2026-12-04 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-real-fake-scoring/spec.md`

## Summary

Entregar una evaluación **local-first** que clasifique una imagen como `real`/`fake`, devuelva un
score en `[0, 1]` junto con etiqueta y versión del modelo, y persista un registro auditable
(hash, modelo, umbral, timestamp). La evaluación se expone vía CLI y como librería importable; el
modelo preentrenado local es la fuente primaria y un servicio externo actúa solo como respaldo
indicando la fuente. Nunca se ejecutan acciones irreversibles.

## Technical Context

**Language/Version**: Python 3.13+

**Primary Dependencies**: `torch`, `transformers`, `pillow` (inferencia local); `huggingface-hub`
y `gradio-client` (respaldo externo). Gestión exclusiva con `uv`.

**Storage**: Archivo local append-only en formato JSONL para el registro auditable, más
configuración en TOML (`tomllib` de la stdlib). Sin base de datos en el MVP.

**Testing**: `pytest` con patrón AAA; *fixtures* sintéticos (imágenes generadas en memoria).

**Target Platform**: CLI en Windows/Linux; procesamiento local por defecto, sin dependencia de red.

**Project Type**: CLI + librería importable, `src-layout` (paquete `deteccion_imagenes_antifraude`).

**Performance Goals**: Evaluación típica en < 15 s por imagen; sostener hasta 100 imágenes/día.

**Constraints**: Score siempre en `[0, 1]`; respaldo externo opt-in y deshabilitado por defecto
(FR-011); sin acciones irreversibles; metadatos auditables obligatorios; CI y `make check` en verde.

**Scale/Scope**: MVP de un solo usuario/proceso, hasta 100 evaluaciones/día.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio | Cómo lo cumple el diseño | Estado |
|-----------|--------------------------|:------:|
| I. Human-in-the-loop | El resultado solo prioriza revisión; no hay bloqueo/sanción/borrado automático | ✅ |
| II. Trazabilidad total | Todo resultado se escribe en el log auditable con hash, modelo, umbral y timestamp | ✅ |
| III. Score en `[0, 1]` | `score` + `label` + `model_version`; nunca solo booleano; umbral configurable | ✅ |
| IV. Calidad reproducible | `uv`, Ruff (`line-length 100`), `pytest`; `make check` en el flujo | ✅ |
| V. Simplicidad / YAGNI | Modelo preentrenado, sin web UI/video/audio, almacenamiento en archivo | ✅ |

No hay violaciones que justificar. La sección *Complexity Tracking* queda vacía.

## Project Structure

### Documentation (this feature)

```text
specs/001-real-fake-scoring/
├── plan.md              # Este archivo
├── research.md          # Fase 0
├── data-model.md        # Fase 1
├── quickstart.md        # Fase 1
├── contracts/           # Fase 1 (CLI, esquema de salida, API y frontend)
├── checklists/          # checklist de requisitos
└── tasks.md             # Fase 2 (/speckit.tasks)
```

### Source Code (repository root)

```text
src/deteccion_imagenes_antifraude/
├── __init__.py          # API pública: evaluate()
├── __main__.py          # punto de entrada `python -m ...`
├── cli.py               # parseo de argumentos, salida legible/estructurada
├── config.py            # umbral, rutas y retención (TOML + defaults)
├── entities.py          # Evaluacion, ImagenAnalizada, ConfiguracionUmbral, AuditRecord
├── inference.py         # orquestación local-first + fallback externo
├── scoring.py           # normalización [0,1], calibración y mapeo a recomendación
├── audit.py             # hashing SHA-256 y escritura append-only del log
└── errors.py            # excepciones y códigos de salida

tests/
├── unit/                # scoring, config, audit, entities
├── integration/         # inferencia con dobles + escritura del log
└── contract/            # contrato de CLI y esquema de salida JSON
```

**Structure Decision**: proyecto único con `src-layout`, reutilizando el prototipo `main.py` como
referencia de la lógica local + fallback, pero moviendo la implementación al paquete. Se añaden
`tests/unit`, `tests/integration` y `tests/contract`.

## Complexity Tracking

> Sin violaciones constitucionales: tabla vacía intencionalmente.

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| — | — | — |
