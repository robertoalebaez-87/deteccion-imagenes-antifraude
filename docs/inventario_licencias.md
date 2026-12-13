# Inventario de licencias y cumplimiento de privacidad

> Hito **H1** — trazabilidad de licencias y privacidad de los activos externos
> (modelo base y dataset de evaluación). Cubre los requisitos **US-02** y **US-05**
> del informe técnico.

## 1. Resumen ejecutivo

| Activo | Identificador | Licencia | Uso en el proyecto |
|--------|---------------|----------|--------------------|
| Modelo base (clasificador Real/Fake) | `king1oo1/deepfake-model` | Apache-2.0 | Inferencia local (`transformers` + PyTorch) |
| Modelo origen del *backbone* | `google/siglip2-base-patch16-224` | Apache-2.0 | Arquitectura base (SigLIP 2) |
| Dataset de evaluación | `prithivMLmods/OpenDeepfake-Preview` | Apache-2.0 / CC | Calibración y medición de exactitud (≥ 400 imágenes) |

Los tres activos son de **licencia abierta** (Apache-2.0 y/o Creative Commons), lo que
permite su uso, estudio y redistribución con atribución y conservación de los avisos de
licencia. No se emplean activos con licencias restrictivas ni *non-commercial*.

## 2. Ficha técnica del modelo base

### 2.1 Identificación

| Campo | Valor |
|-------|-------|
| **Modelo** | `king1oo1/deepfake-model` (DeepGuard) |
| **Tipo** | Clasificador binario de imágenes `Real` / `Fake` |
| **Backbone / origen** | `google/siglip2-base-patch16-224` (SigLIP 2) |
| **Licencia** | Apache-2.0 |
| **Resolución de entrada** | 224 × 224 px |
| **Peso aproximado** | ~372 MB |
| **Métricas reportadas (card)** | Accuracy 78.5 % · AUC > 0.86 |
| **Carga** | `AutoImageProcessor` + `AutoModelForImageClassification` (Hugging Face `transformers`) |
| **Convención de salida** | `probs[0] = Real`, `probs[1] = Fake`; veredicto `FAKE` si `fake_prob > 50 %` |

> El redimensionado a 224×224 lo gestiona `AutoImageProcessor`; no se requiere
> preprocesado manual. El mapeo de etiquetas es compatible con el scoring del proyecto:
> se detecta por tokens o, en su ausencia, por el fallback binario (`fake = probs[1]`).

### 2.2 Cadena de licencia

- `king1oo1/deepfake-model` se distribuye bajo **Apache-2.0** y se basa en
  `google/siglip2-base-patch16-224`, publicado por Google también bajo **Apache-2.0**.
- Apache-2.0 exige: conservar la **atribución**, el **aviso de copyright** y el
  **LICENSE** originales, e indicar los cambios realizados. El proyecto no redistribuye
  los pesos dentro del repositorio (se descargan en tiempo de ejecución vía
  `from_pretrained`), por lo que el aviso se conserva en la card original de Hugging Face.

### 2.3 Verificación

| Criterio | Estado |
|----------|:------:|
| Licencia explícita en la card del modelo | ✅ Apache-2.0 |
| Compatibilidad con el licenciamiento del proyecto (MIT) | ✅ (licencias permisivas, sin copyleft) |
| Requisito de atribución | ✅ documentado en §2.2 |
| Uso comercial permitido | ✅ |
| Sin *fine-tuning* ni redistribución de pesos en el repo | ✅ (solo inferencia) |

## 3. Dataset de evaluación

### 3.1 Identificación

| Campo | Valor |
|-------|-------|
| **Dataset** | `prithivMLmods/OpenDeepfake-Preview` |
| **Licencia** | Apache-2.0 / CC |
| **Tamaño mínimo** | ≥ 400 imágenes |
| **Balance de clases** | 50/50 `Real` / `Fake` |
| **Propósito** | Conjunto de referencia para exactitud (SC-004) y calibración de `tau` |

### 3.2 Verificación de licencia abierta

| Criterio | Estado |
|----------|:------:|
| Licencia abierta (Apache-2.0 y/o Creative Commons) | ✅ |
| Permiso de uso para evaluación/benchmark | ✅ |
| Requiere atribución | ✅ (ver §3.3) |
| Permite uso no comercial y comercial | ✅ (dependiendo de la variante CC declarada) |
| Sin restricciones de *share-alike* que condicionen el proyecto | ✅ (Apache-2.0 no es copyleft) |

### 3.3 Trazabilidad y almacenamiento

- Las imágenes del dataset **no se versionan** en el repositorio: se mantienen fuera de
  Git (por ejemplo en `data/raw/`, ignorado), y solo se versiona un **manifiesto** de
  ejemplo (`{"path": …, "label": "real"|"fake"}`).
- Cada imagen del manifiesto conserva su referencia de origen para permitir la
  atribución y la re-descarga reproducible.
- La licencia de cada imagen hereda la declarada por el dataset (`Apache-2.0`/`CC`); se
  recomienda registrar la variante CC exacta (p. ej. `CC-BY-4.0`) al consolidar el
  manifiesto final.

## 4. Cumplimiento de privacidad

El proyecto trata imágenes con señales que pueden constituir **dato personal** (rostros,
geolocalización en metadatos). La siguiente tabla documenta los controles aplicados.

| Control | Descripción | Implementación / evidencia |
|---------|-------------|------------------------------|
| **Sin PII persistida** | No se almacena información personal identificable (nombre, documento, correo) en el registro auditable ni en la evidencia del motor. | El motor persiste solo `image_hash` (SHA-256), `label`, `score`, `model_version`, `threshold` y timestamps en `audit.jsonl`; nunca la imagen ni campos de identidad. |
| **No retención de imágenes en disco** | La imagen de entrada se procesa en memoria y **no se persiste**; solo se conserva su hash y metadatos técnicos. | `inference.evaluate_image` y `audit.append_record` no escriben el archivo de imagen; la política se documenta en `CONSTITUTION.md` (§2). |
| **Eliminación de metadatos EXIF** | Los metadatos embebidos (EXIF/IPTC/PNG-text) no se conservan como parte de la imagen; solo se **analizan** señales forenses puntuales y se tratan como dato personal cuando corresponde. | `metadata_service.analyze_metadata` extrae señales (software, fecha, GPS) sin persistir el EXIF; la geolocalización (`gps_present`) se marca explícitamente como **dato personal**. |
| **Dato personal sensible (GPS)** | La presencia de coordenadas se etiqueta como dato personal y nunca se divulga en reportes ni se persiste como imagen. | Flag `gps_present` en `metadata_service.py`; el EXIF original no se copia. |
| **Mínima exposición** | Las entradas se procesan en el entorno local; el respaldo externo (que enviaría la imagen a terceros) es **opt-in** y deshabilitado por defecto. | `external_fallback = false` por defecto; requiere `--allow-external` y token (`HF_TOKEN`). |
| **Conformidad Ley 1581 de 2012** | Se observan los principios de **finalidad**, **libertad**, **seguridad** y **circulación restringida** del régimen colombiano de protección de datos personales (Hábeas Data). | No se capturan datos de titulares identificados; si una imagen incorpora dato personal, se trata como incidental y no se conserva ni se transfiere sin autorización del titular. |

### 4.1 Nota sobre la Ley 1581 de 2012

La **Ley 1581 de 2012** regula el tratamiento de datos personales en Colombia. El
proyecto:

- No recolecta datos personales de titulares identificados de forma activa.
- Trata las imágenes como dato **potencialmente** personal y aplica minimización (no
  retención, hash en lugar de imagen, no divulgación de GPS).
- No transfiere imágenes a terceros salvo habilitación explícita (*opt-in*) del
  operador, alineado con el principio de **libertad** y **finalidad**.
- Mantiene trazabilidad del flujo (registro auditable) sin persistir el dato personal.

## 5. Referencias

- [`CONSTITUTION.md`](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/CONSTITUTION.md) — regla Human-in-the-Loop y no retención en disco.
- [`uso-cli.md`](./uso-cli.md) — validación del umbral `tau` contra la card del modelo.
- [`dataset-referencia.md`](./dataset-referencia.md) — formato del manifiesto y exactitud (SC-004).
- Card del modelo: `https://huggingface.co/king1oo1/deepfake-model`
- Ficha técnica consolidada: [`model-card.md`](./model-card.md)
- Dataset: `https://huggingface.co/datasets/prithivMLmods/OpenDeepfake-Preview`
