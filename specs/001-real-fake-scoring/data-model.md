# Phase 1 — Data Model: Scoring Auditable Real/Fake

Modelo de dominio sin dependencias de implementación. Los tipos se expresan en términos de
Python para orientar la codificación, pero la semántica es la del dominio.

## Entidades

### Evaluacion

Resultado inmutable de analizar una imagen. Es lo que se emite al analista y lo que se persiste.

| Campo | Tipo | Reglas | Origen |
|-------|------|--------|--------|
| `image_hash` | `str` | SHA-256 hex, 64 caracteres, obligatorio | FR-005 |
| `label` | `"real" \| "fake"` | Obligatorio, derivado del score vs. umbral | FR-002/FR-003 |
| `score` | `float` | `0.0 <= score <= 1.0`, obligatorio | FR-003/SC-003 |
| `model_version` | `str` | No vacío, obligatorio | FR-003/FR-005 |
| `threshold` | `float` | `0.0 <= threshold <= 1.0`, obligatorio | FR-004 |
| `source` | `"local" \| "external"` | Obligatorio; `external` exige aviso | FR-007 |
| `low_confidence` | `bool` | `true` si `max(prob) < confidence_floor` | Q4 |
| `recommendation` | `"review_priority" \| "standard_flow"` | Derivada: `fake` → revisión prioritaria | FR-004 |
| `created_at` | `datetime` ISO 8601 | Zona UTC, obligatorio | FR-005 |
| `retention_days` | `int` | `> 0`, default `365` | Q3 |

**Invariantes**

- `score` siempre en `[0, 1]` (nunca booleano suelto).
- `label` es consistente con `score` y `threshold` según la política de scoring.
- `source == "external"` implica que el resultado lo indica explícitamente.
- La entidad es inmutable una vez emitida; una nueva evaluación genera un nuevo registro.

### ImagenAnalizada

Archivo de entrada identificado de forma estable.

| Campo | Tipo | Reglas |
|-------|------|--------|
| `path` | `str` | Debe existir y ser legible |
| `image_hash` | `str` | SHA-256 del contenido |
| `size_bytes` | `int` | `> 0` |
| `format` | `"jpeg" \| "png" \| "webp"` | Formato soportado (FR-001) |

**Relación**: una `ImagenAnalizada` puede tener de 1 a N `Evaluacion` en el tiempo; todas comparten
`image_hash` y difieren en `created_at`.

### Configuracion

Parámetros que gobiernan la evaluación. Precedencia: CLI > entorno > TOML > defaults.

| Campo | Tipo | Default | Reglas |
|-------|------|---------|--------|
| `threshold` | `float` | `0.5` | `[0, 1]` (FR-004, Q1) |
| `confidence_floor` | `float` | `0.60` | `[0, 1]` (Q4) |
| `retention_days` | `int` | `365` | `> 0` (Q3) |
| `audit_path` | `str` | `./.deteccion/audit.jsonl` | Ruta escribible |
| `external_fallback` | `bool` | `false` | Opt-in; deshabilitado por defecto (FR-011) |
| `hf_token_env` | `str` | `"HF_TOKEN"` | Nombre de variable de entorno |

### AuditRecord

Representación serializada de `Evaluacion` en el log append-only JSONL. Un objeto JSON por línea,
en el orden de los campos de `Evaluacion`. No contiene bytes de imagen ni datos personales más
allá del hash.

**Atomicidad**: cada registro se escribe como una sola línea y se confirma con `flush` + `fsync`
antes de reportar el resultado. Si una escritura queda truncada, el lector **MUST** ignorar la
última línea inválida y conservar los registros previos; nunca se reescribe el archivo completo.

## Validaciones derivadas de requisitos

| Requisito | Validación |
|-----------|-----------|
| FR-001 | Rechazar formatos distintos de JPEG/PNG/WebP con código de salida `2` |
| FR-002/003 | `label ∈ {real, fake}` y `score ∈ [0,1]` antes de emitir |
| FR-004 | `threshold` configurable y presente en el resultado |
| FR-005 | Todo `Evaluacion` emitido se escribe íntegro en `audit.jsonl` |
| FR-007 | Si `source == external`, el campo se propaga a la salida |
| FR-009 | Archivo inexistente/ilegible → mensaje claro + código `2` |
| FR-010 | Reconstruir `Evaluacion` desde su línea de `AuditRecord` |
| FR-011 | Sin `external_fallback` habilitado, no se contacta ninguna fuente externa |

## Ciclo de vida de una evaluación

```text
recibida → validada → inferida (local → [externo]) → puntuada → persistida → reportada
                                  │
                                  └─ si ambas fuentes fallan → error controlado (sin registro válido)
```

- Un fallo de entrada o de fuentes **no** produce un `AuditRecord` que parezca una evaluación
  válida (edge case de la spec).
- La persistencia ocurre **antes** de reportar al usuario, para no emitir un resultado no auditable.
