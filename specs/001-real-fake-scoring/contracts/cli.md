# Contrato — CLI de evaluación

## Comando

```text
deteccion-imagenes-antifraude evaluate IMAGE [opciones]
```

También disponible como `python -m deteccion_imagenes_antifraude evaluate IMAGE`.

## Argumentos y opciones

| Elemento | Tipo | Obligatorio | Default | Descripción |
|----------|------|:-----------:|---------|-------------|
| `IMAGE` | ruta | Sí | — | Archivo JPEG/PNG/WebP a evaluar |
| `--threshold` | float `[0,1]` | No | `0.5` | Umbral para recomendar revisión |
| `--format` | `text` \| `json` | No | `text` | Formato de salida |
| `--config` | ruta | No | `./.deteccion/config.toml` | Configuración TOML |
| `--audit-path` | ruta | No | `./.deteccion/audit.jsonl` | Destino del log auditable |
| `--allow-external` | flag | No | desactivado | Habilita el respaldo externo (opt-in, FR-011) |

## Salida legible (`--format text`)

```text
Veredicto: FAKE
Score: 0.873
Modelo: king1oo1/deepfake-model@<sha>
Umbral: 0.50
Fuente: local
Confianza: alta
Recomendación: revisión prioritaria
Registro: .deteccion/audit.jsonl#<n>
```

- `Confianza` es `baja` cuando `low_confidence = true`.
- Nunca se imprime "bloqueado", "sancionado" ni equivalente: el sistema no actúa.

## Salida estructurada (`--format json`)

Un único objeto JSON conforme a [`result.schema.json`](./result.schema.json), escrito en stdout.

```json
{
  "image_hash": "3f2a…",
  "label": "fake",
  "score": 0.873,
  "model_version": "king1oo1/deepfake-model@abc1234",
  "threshold": 0.5,
  "source": "local",
  "low_confidence": false,
  "recommendation": "review_priority",
  "created_at": "2026-12-04T10:15:00Z",
  "retention_days": 365
}
```

## Códigos de salida

| Código | Significado |
|:------:|-------------|
| `0` | Evaluación exitosa y persistida |
| `2` | Entrada inválida: archivo inexistente, ilegible o formato no soportado |
| `3` | Fuentes no disponibles (local y respaldo externo habilitado) |
| `4` | Error de configuración (valores fuera de rango o ruta no escribible) |

## Errores estructurados

Cuando `--format json` está activo y la evaluación falla, el sistema escribe a **stderr** un único
objeto conforme a este esquema, sin emitir resultado:

```json
{ "error": "formato no soportado: bmp", "code": 2 }
```

Con `--format text`, el error se escribe legible en stderr. En ningún caso se emite un
`AuditRecord` que parezca una evaluación válida.

## Garantías del contrato

- La salida JSON valida contra `result.schema.json` en el 100% de los casos exitosos.
- `text` y `json` contienen la misma información.
- Si el código de salida no es `0`, no se emite un resultado ni un `AuditRecord` válido.
- El registro auditable se escribe antes de imprimir el resultado.
