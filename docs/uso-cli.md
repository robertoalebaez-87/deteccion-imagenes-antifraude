# Uso de la CLI

`deteccion-imagenes-antifraude` evalúa una imagen y emite un score auditable para priorizar la
revisión humana. No bloquea, sanciona ni borra nada: el único efecto secundario es la escritura del
registro auditable.

## Comando

```text
deteccion-imagenes-antifraude evaluate IMAGE [opciones]
```

También disponible como `uv run python -m deteccion_imagenes_antifraude evaluate IMAGE`.

Si configuras `image_dir`, puedes pasar solo el nombre del archivo (la ruta se resuelve contra ese
directorio). Con `make`, basta con: `make run IMAGEN=foto_local.jpg`.

## Opciones

| Opción | Tipo | Default | Descripción |
|--------|------|---------|-------------|
| `IMAGE` | ruta o nombre | — | Archivo JPEG, PNG o WebP; solo nombre si `image_dir` está configurado |
| `--tau`, `--threshold` | float `[0,1]` | `0.5` | tau (umbral) de decisión Real/Fake |
| `--format` | `text` \| `json` | `text` | Formato de salida |
| `--config` | ruta | `./.deteccion/config.toml` | Configuración TOML |
| `--audit-path` | ruta | `./.deteccion/audit.jsonl` | Destino del registro auditable |
| `--allow-external` | flag | desactivado | Habilita el respaldo externo (opt-in) |

## Ejemplos

```powershell
uv run deteccion-imagenes-antifraude evaluate .\muestra.jpg
uv run deteccion-imagenes-antifraude evaluate .\muestra.png --format json
uv run deteccion-imagenes-antifraude evaluate .\muestra.webp --tau 0.7
```

```bash
uv run deteccion-imagenes-antifraude evaluate ./muestra.jpg
```

Salida legible:

```text
## Verdict: Fake
**Confidence:** 87.3%

---
Real: 12.7%
Fake: 87.3%
Fuente: modelo local (king1oo1/deepfake-model)
```

Con `--format json` se escribe un único objeto JSON en stdout conforme a
[`result.schema.json`](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/specs/001-real-fake-scoring/contracts/result.schema.json).

## Códigos de salida

| Código | Significado |
|:------:|-------------|
| `0` | Evaluación exitosa y persistida |
| `2` | Entrada inválida (no existe, ilegible o formato no soportado) |
| `3` | Fuentes no disponibles (local caído y respaldo deshabilitado o fallido) |
| `4` | Error de configuración (valor fuera de rango o ruta no escribible) |

Con `--format json`, los errores se escriben a **stderr** como
`{"error": "...", "code": N}` y nunca se emite un registro válido.

## Configuración

Precedencia: CLI > entorno > TOML > defaults (`0.5`, `0.60`, `365` días, `./.deteccion/audit.jsonl`).

```toml
# .deteccion/config.toml
threshold = 0.5
confidence_floor = 0.6
retention_days = 365
audit_path = ".deteccion/audit.jsonl"
external_fallback = false
hf_token_env = "HF_TOKEN"
image_dir = "C:\\Users\\Papito\\Pictures"
```

Variables de entorno: `DETECCION_THRESHOLD`, `DETECCION_CONFIDENCE_FLOOR`,
`DETECCION_RETENTION_DAYS`, `DETECCION_AUDIT_PATH`, `DETECCION_EXTERNAL_FALLBACK`,
`DETECCION_HF_TOKEN_ENV`, `DETECCION_IMAGE_DIR`.

## tau (umbral)

**tau (umbral)** es el punto de corte de decisión en `[0, 1]`: si el score (probabilidad de "fake")
es `>= tau`, la evaluación se etiqueta `fake` con recomendación `review_priority`; si es menor, se
etiqueta `real` con flujo normal.

```python
label = "fake" if score >= tau else "real"
```

- **Default:** `0.5` (50%).
- **Ajuste:** `--tau` (alias `--threshold`), `DETECCION_THRESHOLD`, o `threshold` en el TOML.
  Precedencia: CLI > entorno > TOML > default.
- **No confundir con** `confidence_floor`: `tau` decide la etiqueta; `confidence_floor` marca
  `low_confidence` cuando la probabilidad máxima del modelo cae por debajo de ese piso.

### Validación contra la documentación del modelo

El modelo local `king1oo1/deepfake-model` (DeepGuard) es un clasificador **binario** (`Real`/`Fake`)
basado en `google/siglip2-base-patch16-224`, con entrada de **224×224 px**, ~372 MB y métricas
reportadas de Accuracy 78.5% y AUC > 0.86. Su card de uso recomienda el veredicto
`FAKE si fake_prob > 50%`, con las clases ordenadas `probs[0] = Real`, `probs[1] = Fake`.

- El default `tau = 0.5` coincide con el criterio del modelo (`fake > 50%`).
- El mapeo de etiquetas (`Real` en índice 0, `Fake` en índice 1) es compatible con el scoring: se
  detecta por tokens o, en ausencia de ellos, por el fallback binario (`fake = probs[1]`).
- El redimensionado a 224×224 lo gestiona `AutoImageProcessor`; no se requiere preprocesado manual.

Para antifraude se recomienda **calibrar `tau`** con el conjunto de referencia (ROC-AUC / precisión
/ recall) antes de subirlo por encima de `0.5`; el umbral se registra en cada línea del audit
(`threshold` en el JSON) para trazabilidad.

## Respaldo externo (opt-in)

Por defecto solo se usa el modelo local. El respaldo externo se contacta únicamente con
`--allow-external` (o `external_fallback = true`) y requiere el token indicado por `hf_token_env`
(`HF_TOKEN` por defecto). Cuando se usa, el resultado lo indica con `source = "external"`.

## Registro auditable

Cada evaluación se agrega como una línea JSON (append-only) con `flush` + `fsync` antes de
reportarse. Las líneas truncadas o inválidas se ignoran al leer y los registros previos se conservan.
