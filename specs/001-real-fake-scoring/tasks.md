---

description: "Task list for Scoring Auditable Real/Fake"
---

# Tasks: Scoring Auditable Real/Fake

**Input**: Design documents from `/specs/001-real-fake-scoring/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md),
[data-model.md](./data-model.md), [contracts/](./contracts/)

**Tests**: Incluidas: la constitución exige `pytest` (patrón AAA) y la puerta `make check`.

**Organization**: Tareas agrupadas por historia de usuario para implementación y prueba
independientes.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: paralelizable (archivos distintos, sin dependencias pendientes)
- **[Story]**: `US1`, `US2`, `US3`
- Rutas de archivo exactas en cada tarea

## Path Conventions

- Proyecto único con `src-layout`: `src/deteccion_imagenes_antifraude/`, `tests/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Estructura e infraestructura base del paquete.

- [x] T001 Crear estructura del paquete y de pruebas per plan.md: `src/deteccion_imagenes_antifraude/{__init__.py,__main__.py,cli.py,config.py,entities.py,inference.py,scoring.py,audit.py,errors.py}` y `tests/{unit,integration,contract}/`.
- [x] T002 [P] Verificar/completar configuración de herramientas en `pyproject.toml` (Ruff `line-length = 100`, comillas dobles, `pytest` `testpaths`). Sin dependencias nuevas salvo `uv add --dev`.
- [x] T003 [P] Añadir `.deteccion/` a `.gitignore` para no versionar el log auditable ni la configuración local.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Núcleo que todas las historias necesitan.

**⚠️ CRITICAL**: Ninguna historia comienza hasta completar esta fase.

- [x] T004 [P] Implementar entidades de dominio en `src/deteccion_imagenes_antifraude/entities.py` según `data-model.md`: `Evaluacion.score`, `Evaluacion.label`, `Evaluacion.model_version`, `Evaluacion.threshold`, `Evaluacion.source`, `Evaluacion.low_confidence`, `Evaluacion.recommendation`, `Evaluacion.created_at`, `Evaluacion.retention_days`; `ImagenAnalizada.image_hash`, `ImagenAnalizada.format`, `ImagenAnalizada.size_bytes`; `Configuracion.threshold`, `Configuracion.confidence_floor`, `Configuracion.retention_days`, `Configuracion.audit_path`, `Configuracion.external_fallback`, `Configuracion.hf_token_env`.
- [x] T005 [P] Implementar excepciones y códigos de salida en `src/deteccion_imagenes_antifraude/errors.py` (`0`, `2`, `3`, `4`) según `contracts/cli.md`.
- [x] T006 Implementar carga de configuración en `src/deteccion_imagenes_antifraude/config.py` con precedencia CLI > entorno > TOML > defaults, citando `Configuracion.threshold`, `Configuracion.confidence_floor`, `Configuracion.retention_days`, `Configuracion.audit_path`, `Configuracion.external_fallback`, `Configuracion.hf_token_env` de `data-model.md`.
- [x] T007 [P] Implementar en `src/deteccion_imagenes_antifraude/audit.py` el hashing SHA-256 (`ImagenAnalizada.image_hash`) y el escritor append-only JSONL (`Evaluacion.*`).
- [x] T008 [P] Implementar en `src/deteccion_imagenes_antifraude/scoring.py` la normalización softmax, el recorte a `[0,1]`, el mapeo `label`/`recommendation` y `low_confidence` según `data-model.md` (`Evaluacion.score`, `Evaluacion.label`, `Evaluacion.recommendation`, `Evaluacion.low_confidence`).
- [x] T009 Implementar orquestación en `src/deteccion_imagenes_antifraude/inference.py`: fuente local-first y respaldo externo, exponiendo `model_version` (`Evaluacion.model_version`, `Evaluacion.source`); depende de T008.

**Checkpoint**: base lista para las historias.

---

## Phase 3: User Story 1 - Obtener un score auditable (Priority: P1) 🎯 MVP

**Goal**: Evaluar una imagen y devolver etiqueta, score en `[0,1]` y versión del modelo, sin
acciones irreversibles.

**Independent Test**: con una imagen válida, la CLI devuelve etiqueta/score/modelo y no ejecuta
efectos más allá de escribir el registro.

### Tests for User Story 1

- [x] T010 [P] [US1] Pruebas unitarias de scoring en `tests/unit/test_scoring.py` (rango `[0,1]`, mapeo label/recommendation, `low_confidence`).
- [x] T011 [P] [US1] Prueba de contrato del esquema en `tests/contract/test_result_schema.py` contra `specs/001-real-fake-scoring/contracts/result.schema.json`.
- [x] T012 [P] [US1] Prueba de integración de evaluación local en `tests/integration/test_evaluate_local.py` (usa doble de inferencia; verifica `Evaluacion` y `AuditRecord`).

### Implementation for User Story 1

- [x] T013 [US1] Implementar ruta de salida legible (`--format text`) en `src/deteccion_imagenes_antifraude/cli.py`; depende de T004–T009.
- [x] T014 [US1] Implementar `src/deteccion_imagenes_antifraude/__main__.py` y la API pública `evaluate()` en `src/deteccion_imagenes_antifraude/__init__.py`.
- [x] T015 [US1] Garantizar en `src/deteccion_imagenes_antifraude/cli.py` la coherencia `label`↔`score`↔`threshold` y que el único efecto secundario sea el registro auditable (sin bloqueo/sanción/borrado).

**Checkpoint**: US1 funcional y verificable de forma independiente (MVP).

---

## Phase 4: User Story 2 - Auditar el resultado (Priority: P2)

**Goal**: Persistir y reconstruir el registro auditable de cada evaluación.

**Independent Test**: tras evaluar, el registro contiene hash, modelo, umbral y timestamp, y se
puede reconstruir como `Evaluacion`.

### Tests for User Story 2

- [x] T016 [P] [US2] Pruebas unitarias de auditoría en `tests/unit/test_audit.py` (hash SHA-256, campos del registro, reconstrucción, retención).

### Implementation for User Story 2

- [x] T017 [US2] Implementar la construcción y persistencia del `AuditRecord` **antes** de reportar en `src/deteccion_imagenes_antifraude/audit.py` con escritura atómica (`flush` + `fsync`) (`Evaluacion.image_hash`, `Evaluacion.model_version`, `Evaluacion.threshold`, `Evaluacion.created_at`).
- [x] T018 [US2] Implementar la reconstrucción/lectura de registros en `src/deteccion_imagenes_antifraude/audit.py` (`Evaluacion` reconstruible, FR-010).
- [x] T019 [US2] Aplicar `retention_days` (default 365) en `src/deteccion_imagenes_antifraude/config.py` y en el registro (`Evaluacion.retention_days`).

**Checkpoint**: US1 y US2 funcionan y son auditables.

---

## Phase 5: User Story 3 - Integrar en un flujo de revisión (Priority: P3)

**Goal**: Salida estructurada consumible por herramientas, manejo de errores y respaldo indicado.

**Independent Test**: `--format json` valida contra el esquema; entradas inválidas y fallos de
fuentes devuelven códigos `2`/`3`; el respaldo se marca como `external`.

### Tests for User Story 3

- [x] T020 [P] [US3] Prueba de contrato de salida JSON en `tests/contract/test_cli_json.py` contra `contracts/result.schema.json`.
- [x] T021 [P] [US3] Prueba de integración de respaldo en `tests/integration/test_fallback.py` (`Evaluacion.source == "external"` con `--allow-external`; sin él → `3` y sin contacto externo).

### Implementation for User Story 3

- [x] T022 [US3] Implementar `--format json` en `src/deteccion_imagenes_antifraude/cli.py`.
- [x] T023 [US3] Implementar manejo de errores, validación de formatos JPEG/PNG/WebP y códigos `2`/`3`/`4` (incluido error JSON en stderr) en `src/deteccion_imagenes_antifraude/cli.py` y `src/deteccion_imagenes_antifraude/errors.py` (FR-001, FR-009).
- [x] T024 [US3] Implementar indicación de respaldo y `--allow-external` (opt-in, deshabilitado por defecto; sin él no se contacta ninguna fuente externa) en `src/deteccion_imagenes_antifraude/inference.py` y `src/deteccion_imagenes_antifraude/cli.py` (`Evaluacion.source`, FR-007, FR-011).
- [x] T025 [P] [US3] Documentar el uso de la CLI en `README.md` y `docs/`.

**Checkpoint**: las tres historias funcionan de forma independiente.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [x] T026 [P] Añadir generación de imágenes sintéticas para pruebas en `tests/conftest.py` (sin datos reales).
- [x] T027 [P] Actualizar `CONSTITUTION.md` y `.specify/memory/constitution.md` si hubo cambios arquitectónicos o de proceso (gobernanza).
- [x] T028 Ejecutar `make lint`, `make format`, `make test` y `make check`; corregir hallazgos.
- [x] T029 Ejecutar los escenarios de `quickstart.md` y registrar resultados.
- [x] T030 Reemplazar el prototipo `main.py` por un wrapper fino hacia la CLI del paquete (o retirarlo) y actualizar `README.md`.
- [x] T031 [P] Crear el arnés de evaluación de exactitud sobre el conjunto etiquetado en `scripts/evaluate_accuracy.py` (SC-004) y documentar el dataset de referencia.
- [x] T032 [P] Crear el benchmark de latencia y volumen (100/día) en `scripts/benchmark.py` (SC-001, SC-007).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sin dependencias.
- **Foundational (Phase 2)**: depende de Setup; **bloquea** todas las historias.
- **User Stories (Phase 3–5)**: dependen de Foundational; pueden ir en paralelo o en orden P1→P2→P3.
- **Polish (Phase 6)**: depende de las historias deseadas.

### User Story Dependencies

- **US1 (P1)**: tras Foundational; sin dependencia de otras historias.
- **US2 (P2)**: tras Foundational; integra con US1 pero es testeable sola.
- **US3 (P3)**: tras Foundational; reutiliza US1/US2 pero es testeable sola.

### Within Each User Story

- Tests antes de la implementación (deben fallar primero).
- Modelos → servicios → CLI → integración.

---

## Parallel Opportunities

- Setup: T002 y T003 en paralelo.
- Foundational: T004, T005, T007 y T008 en paralelo; T006 y T009 en secuencia.
- US1: T010, T011 y T012 en paralelo.
- US3: T020 y T021 en paralelo; T025 en paralelo.
- Polish: T026, T027, T031 y T032 en paralelo.

## Parallel Example: Foundational

```bash
Task: "Implementar entidades en src/deteccion_imagenes_antifraude/entities.py (T004)"
Task: "Implementar excepciones en src/deteccion_imagenes_antifraude/errors.py (T005)"
Task: "Implementar hashing + JSONL en src/deteccion_imagenes_antifraude/audit.py (T007)"
Task: "Implementar scoring en src/deteccion_imagenes_antifraude/scoring.py (T008)"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 (Setup).
2. Phase 2 (Foundational).
3. Phase 3 (US1).
4. **STOP and VALIDATE**: probar US1 de forma independiente.
5. Demo/deploy si está listo.

### Incremental Delivery

1. Setup + Foundational → base lista.
2. US1 → validar → MVP.
3. US2 → validar auditoría.
4. US3 → validar integración/JSON/errores.
5. Polish → `make check` verde + quickstart.

## Notes

- `[P]` = archivos distintos, sin dependencias pendientes.
- Cada historia es completable y testeable por separado.
- Verificar que las pruebas fallan antes de implementar.
- Commit por tarea o grupo lógico (Conventional Commits).
