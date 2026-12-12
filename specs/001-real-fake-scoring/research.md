# Phase 0 — Research: Scoring Auditable Real/Fake

Todas las incógnitas del contexto técnico quedan resueltas aquí. Sin marcadores pendientes.

## R1. Modelo de inferencia primario

- **Decision**: Usar un modelo preentrenado local de clasificación de imágenes
  (`king1oo1/deepfake-model`) cargado con `transformers`, ejecutado en CPU/GPU local.
- **Rationale**: cumple "local-first", evita enviar PII a terceros, funciona sin red y respeta
  YAGNI (no entrenar).
- **Alternatives considered**: (a) depender solo del Space externo — rechazado por privacidad y
  disponibilidad; (b) entrenar un modelo propio — fuera de alcance por la constitución.

## R2. Fuente de respaldo

- **Decision**: Un Space de Hugging Face vía `gradio-client`
  (`shoaibliaqat/deepfake-detector-api-v2`) como fallback, **opt-in** (deshabilitado por defecto),
  solo si el modelo local no está disponible, el respaldo está habilitado explícitamente y hay
  `HF_TOKEN`. El resultado marca `source = "external"`.
- **Rationale**: mantiene continuidad operativa sin comprometer el camino primario local.
- **Alternatives considered**: fallar siempre sin respaldo — rechazado (SC-006 pide 95% de
  resultados); segundo modelo local — mayor complejidad sin beneficio claro en MVP.

## R3. Normalización del score

- **Decision**: aplicar `softmax` sobre los logits, agregar las etiquetas tipo "fake"/"ai"/
  "artificial" en un único `fake_score`, y recortar a `[0, 1]`. Si no se reconocen etiquetas,
  usar `probs[1]` como `fake` y `probs[0]` como `real`.
- **Rationale**: garantiza el rango `[0, 1]` y una semántica estable independiente del modelo.
- **Alternatives considered**: umbral sobre logits crudos — rechazado (no acotado, no calibrable).

## R4. Umbral y calibración

- **Decision**: Umbral por defecto `0.5`, configurable (CLI/entorno/config). La calibración formal
  (ROC-AUC) se pospone a una tarea de evaluación, no bloquea el MVP.
- **Rationale**: `0.5` es un default razonable y trazable; la constitución exige umbral
  configurable, no calibrado aún.
- **Alternatives considered**: umbral fijo no configurable — viola FR-004.

## R5. Identificación de la imagen

- **Decision**: Hash **SHA-256** del contenido del archivo, en hexadecimal; se guarda en el
  registro auditable y permite reconocer duplicados.
- **Rationale**: determinista, sin dependencias externas, suficiente para auditoría.
- **Alternatives considered**: `dHash` perceptual — útil para similitud, pero no necesario para
  trazabilidad en el MVP (YAGNI); se difiere.

## R6. Almacenamiento auditable

- **Decision**: Log **append-only** en JSONL (una línea JSON por evaluación) en una ruta
  configurable (por defecto `./.deteccion/audit.jsonl`). No se almacenan los bytes de la imagen.
- **Rationale**: simple, legible, reconstruible y sin base de datos (YAGNI); cumple FR-005 y
  "datos de entrada no se versionan".
- **Alternatives considered**: SQLite — innecesario para ≤100/día; base de datos externa —
  rechazada por complejidad y privacidad.

## R7. Retención

- **Decision**: Retención configurable con valor por defecto de **365 días**; la limpieza es un
  proceso explícito (no automático en la evaluación). El registro guarda `retention_days`.
- **Rationale**: cumple la clarificación Q3 sin introducir borrados implícitos (constitución I/II).
- **Alternatives considered**: borrado automático por antigüedad — riesgo de destrucción no
  auditada; se evita.

## R8. Advertencia de baja confiabilidad

- **Decision**: Marcar `low_confidence = true` cuando la probabilidad máxima sea menor que un
  umbral de confianza configurable (default `0.60`), cubriendo imágenes no relacionadas con
  personas sin necesidad de un detector de rostros.
- **Rationale**: implementa Q4 con bajo costo y sin dependencias nuevas.
- **Alternatives considered**: detector de rostros dedicado — añade dependencia y complejidad
  fuera del MVP.

## R9. Contrato de CLI y códigos de salida

- **Decision**: Comando `evaluate <imagen>` con `--threshold`, `--format text|json`, `--config` y
  `--audit-path`. Códigos: `0` éxito, `2` entrada inválida/ilegible, `3` fuentes no disponibles,
  `4` error de configuración.
- **Rationale**: interfaz mínima, scriptable y verificable; separa error de usuario de error de
  sistema.
- **Alternatives considered**: API HTTP — fuera de alcance (constitución y spec).

## R10. Gestión de dependencias y configuración

- **Decision**: Dependencias ya presentes en `pyproject.toml`; no se añaden paquetes nuevos. Se
  usa `dataclasses` y `json` de la stdlib. Precedencia de configuración: CLI > entorno > TOML >
  defaults.
- **Rationale**: respeta `uv` como gestor único y evita dependencias innecesarias.
- **Alternatives considered**: `pydantic` para validación — no es dependencia actual; se difiere.
