# Model Card — `king1oo1/deepfake-model` (DeepGuard)

> Ficha técnica del modelo base del proyecto. Cubre el criterio de aceptación de **US-02**
> (verificación de licencia abierta y compatibilidad de entrada) y complementa el
> [`inventario de licencias`](./inventario_licencias.md). Datos verificados contra la card
> pública de Hugging Face.

## 1. Detalles del modelo

| Campo | Valor |
|-------|-------|
| **Identificador** | [`king1oo1/deepfake-model`](https://huggingface.co/king1oo1/deepfake-model) |
| **Alias** | DeepGuard (Deepfake Model) |
| **Tarea** | Clasificación binaria de imágenes (`Real` / `Fake`) |
| **Arquitectura** | SigLIP 2 (Vision Transformer) |
| **Modelo base** | `google/siglip2-base-patch16-224` |
| **Licencia** | Apache-2.0 |
| **Tamaño** | ~372 MB · 92.9 M parámetros · F32 |
| **Formato** | Safetensors · PyTorch |

## 2. Uso previsto y limitaciones

- **Uso previsto**: detectar imágenes sintéticas/deepfake y priorizar la revisión humana
  en flujos antifraude. En este proyecto es el motor local de clasificación Real/Fake.
- **Fuera de alcance**: no verifica identidad ni atribuye autoría; no distingue
  manipulaciones faciales específicas (face swap). Su salida es un **score**, nunca un
  veredicto automático.
- **Limitaciones**: entrenado sobre rostros y escenas sintéticas; ante dominios fuera de
  distribución puede degradarse. El proyecto lo marca con `low_confidence` cuando la
  probabilidad máxima queda por debajo del umbral de confianza configurable.

## 3. Compatibilidad de entrada/salida

| Aspecto | Detalle |
|---------|---------|
| **Resolución de entrada** | 224 × 224 px (el redimensionado lo hace `AutoImageProcessor`) |
| **Carga** | `AutoImageProcessor` + `AutoModelForImageClassification` (`transformers`) |
| **Convención de salida** | `probs[0] = Real`, `probs[1] = Fake`; veredicto `FAKE` si `fake_prob > 50 %` |
| **Normalización en el proyecto** | softmax sobre logits, recorte a `[0, 1]` y mapeo a `real`/`fake` |

## 4. Datos de entrenamiento

Fine-tune sobre un dataset balanceado de 40 000 imágenes (20 000 real / 20 000 fake),
muestreado de cinco fuentes:

| Dataset | Descripción |
|---------|-------------|
| `manjilkarki/deepfake-and-real-images` | 190k rostros reales/manipulados, 256×256 |
| `hamzaboulahia/hardfakevsrealfaces` | 1 288 imágenes de alta calidad (StyleGAN2) |
| `muhammadbilal6305/200k-real-vs-ai-visuals-by-mbilal` | 200k de FaceForensics++, DFDC, Celeb-DF, SD |
| `ayushmandatta1/deepdetect-2025` | 112k imágenes multi-categoría (DALL·E 3, Midjourney, SD 3) |
| `hiddenplant/sut-project` | Midjourney V6, Flux, NanoBanana (SDXL) |

## 5. Métricas reportadas

| Métrica | Valor |
|---------|-------|
| Accuracy | 78.5 % |
| AUC | > 0.86 |
| F1 | ~0.78 |

> Estas métricas son las declaradas por la card del autor sobre su validación; la
> medición independiente del proyecto (SC-004) se documenta en
> [`dataset-referencia.md`](./dataset-referencia.md) y se calcula con
> `scripts/evaluate_accuracy.py`.

## 6. Licencia y atribución

- **Apache-2.0**, basado en `google/siglip2-base-patch16-224` (también Apache-2.0).
- Obligaciones: conservar atribución, aviso de copyright y `LICENSE` originales, e indicar
  cambios. El proyecto no redistribuye pesos dentro del repositorio (se descargan en
  tiempo de ejecución vía `from_pretrained`); el aviso se conserva en la card original.
- Compatible con la licencia MIT del proyecto (permisiva, sin copyleft). Uso comercial
  permitido.

## 7. Disponibilidad MaaS (respaldo externo)

| Campo | Valor |
|-------|-------|
| **Space** | [`shoaibliaqat/deepfake-detector-api-v2`](https://huggingface.co/spaces/shoaibliaqat/deepfake-detector-api-v2) |
| **Endpoint de imagen** | `/predict_image` (devuelve `Verdict` y `Confidence %`) |
| **Endpoint de video** | `/predict_video` |
| **Modo** | ZeroGPU; puede requerir `HF_TOKEN` para cuota propia |
| **Uso en el proyecto** | Respaldo **opt-in** (`--allow-external`), deshabilitado por defecto (FR-011) |

La verificación de conectividad (HTTP 200 y extracción de score en `[0, 1]` sin descarga de
pesos) se ejecuta con `scripts/check_maas.py`; resultado documentado en
[`docs/qa/check-connectivity.md`](./qa/check-connectivity.md).

## 8. Referencias

- Card del modelo: <https://huggingface.co/king1oo1/deepfake-model>
- Space MaaS: <https://huggingface.co/spaces/shoaibliaqat/deepfake-detector-api-v2>
- [`inventario_licencias.md`](./inventario_licencias.md) — cadena de licencia y privacidad.
- [`uso-cli.md`](./uso-cli.md) — validación del umbral `tau` contra la card del modelo.
