# Model card · Detección de imágenes Real/Fake

> Documento vivo. Solo declara lo que está medido o verificado en el repositorio;
> las métricas pendientes se marcan como tales y no se inventan.
> Complementa el [`inventario de licencias`](./inventario_licencias.md) y cubre el
> criterio de aceptación de **US-02** (licencia abierta y compatibilidad de entrada).

## 1. Identidad del modelo

| Campo | Valor |
|---|---|
| Modelo base | [`king1oo1/deepfake-model`](https://huggingface.co/king1oo1/deepfake-model) (DeepGuard) |
| Revisión fijada | `d0bb73205003d6b4c5a312d071e12304ef819111` (`DETECCION_MODEL_REVISION`) |
| Modelo del que deriva | `google/siglip2-base-patch16-224` |
| Arquitectura | SigLIP 2 (Vision Transformer), `transformers` + PyTorch |
| Licencia del modelo | Apache-2.0 (según el proyecto original) |
| Tamaño / formato | ~372 MB · 92.9 M parámetros · F32 · Safetensors |
| Entrada | Imagen RGB de 224×224 procesada por `AutoImageProcessor` |
| Salida | Clases Real/Fake; el score es la probabilidad agregada de “fake” |
| Uso en la plataforma | Priorización de casos; **no** emite veredicto de fraude |

## 2. Uso previsto y no-propósito

- Apoyar la revisión humana en procesos antifraude, priorizando imágenes con mayor probabilidad de
  síntesis o manipulación.
- Servir como evidencia contextual junto con metadatos, forense digital, Grad-CAM, hashes y el
  historial auditable del caso.

**No** es un peritaje forense ni una prueba de culpabilidad, no verifica identidad, no localiza
rostros ni compara personas, no detecta todos los tipos de manipulación (retoque local sutil,
documentos alterados o ataques adversariales) y no sustituye la decisión del analista, del
supervisor ni del auditor.

## 3. Compatibilidad de entrada/salida

| Aspecto | Detalle |
|---|---|
| Resolución de entrada | 224 × 224 px (el redimensionado lo hace `AutoImageProcessor`) |
| Carga | `AutoImageProcessor` + `AutoModelForImageClassification` (`transformers`) |
| Convención de salida | `probs[0] = Real`, `probs[1] = Fake`; veredicto `FAKE` si `fake_prob > 50 %` |
| Normalización en el proyecto | softmax sobre logits, recorte a `[0, 1]` y mapeo a `real`/`fake` |

## 4. Datos de entrenamiento

El modelo fue entrenado por un tercero y este repositorio no redistribuye el dataset.
Según la card del autor, el fine-tune usó un conjunto balanceado de ~40 000 imágenes
(20 000 real / 20 000 fake) muestreadas de cinco fuentes:

| Dataset | Descripción |
|---|---|
| `manjilkarki/deepfake-and-real-images` | 190k rostros reales/manipulados, 256×256 |
| `hamzaboulahia/hardfakevsrealfaces` | 1 288 imágenes de alta calidad (StyleGAN2) |
| `muhammadbilal6305/200k-real-vs-ai-visuals-by-mbilal` | 200k de FaceForensics++, DFDC, Celeb-DF, SD |
| `ayushmandatta1/deepdetect-2025` | 112k imágenes multi-categoría (DALL·E 3, Midjourney, SD 3) |
| `hiddenplant/sut-project` | Midjourney V6, Flux, NanoBanana (SDXL) |

La plataforma no declara composición demográfica, edades, géneros ni población de origen, y no
afirma que el modelo generalice a documentos, rostros, capturas o dominios distintos de los usados
en su entrenamiento.

## 5. Métricas y calibración

### 5.1 Reportadas por el autor

| Métrica | Valor |
|---|---|
| Accuracy | 78.5 % |
| AUC | > 0.86 |
| F1 | ~0.78 |

Son las métricas declaradas en la card del autor sobre su propia validación; no son una medición
independiente de este proyecto.

### 5.2 Evaluación congelada del proyecto

`scripts/evaluate.py` calibra el umbral **solo** sobre `val` buscando `Recall Fake >= 0.70` y
`FPR Real <= 0.05`, y evalúa `test` una sola vez en `reports/test_frozen.json`. Requiere
`data/splits_manifest.json` (no versionado) y un archivo de scores (`--scores` o proveedor
inyectable). `scripts/benchmark.py` mide latencia p95 y capacidad diaria.

**Última evaluación congelada publicada: NO CONCLUYENTE.**

| Métrica (test) | Valor |
|---|---|
| Casos | 3 |
| Umbral calibrado en `val` | 0.939982 |
| Recall Fake | 0.0 |
| FPR Real | 0.0 |
| Exactitud | 0.667 |

Con tres casos (un Fake, dos Real) ningún porcentaje mide desempeño: el único Fake
quedó por debajo del umbral y el intervalo de confianza abarcaría casi todo `[0, 1]`.
Estos números solo documentan que el split es demasiado pequeño para decidir.

- `config/threshold.yaml` mantiene el umbral operativo en **0.50** (criterio por
  defecto del modelo), no el 0.94 del reporte congelado: adoptar ese valor con esta
  muestra sería sobreajustar la validación.
- La plataforma muestra ambos umbrales y advierte cuando difieren; el reporte se
  marca como “muestra insuficiente” por debajo de 30 casos.
- No se debe presentar sensibilidad, especificidad, AUC ni exactitud como
  desempeño del modelo hasta ampliar el conjunto de referencia y repetir la
  evaluación.

## 6. Decisión operativa

- `score = P(fake)` agregada de las etiquetas del modelo.
- `label = fake` si `score >= tau` (por defecto `0.5`).
- `low_confidence = max(probabilidad) < 0.6`.
- La **decisión del caso** (Real/Fake) es humana y se guarda aparte del resultado del modelo.
- La prioridad de revisión combina score, umbral y baja confianza.

## 7. Explicabilidad

Grad-CAM sobre la última capa del encoder visual, con respaldo por gradiente de píxeles. El mapa
resalta atención del modelo, **no** una lesión ni una prueba de manipulación. La UI muestra el mapa
de calor, las regiones de mayor atención y un resumen por regiones.

## 8. Limitaciones conocidas

- Probabilidad global de la imagen completa; no señala artefactos concretos.
- Sensible a compresión, redimensionado, recapturas y dominios distintos al entrenamiento.
- La calibración y las métricas por subgrupo están pendientes.
- El respaldo externo opcional (`gradio-client`, extra `external`) usa otro modelo y otra
  distribución; debe analizarse por separado (`source=external`).

## 9. Privacidad y seguridad

- La evidencia se guarda localmente en `.deteccion/` con rutas relativas controladas.
- La imagen puede contener datos personales: aplicar retención, cifrado y control de acceso.
- El fallback externo está desactivado por defecto; si se habilita, la imagen sale del equipo.
- Los reportes y exportaciones contienen datos del caso: tratarlos como confidenciales.

## 10. Licencia y atribución

- **Apache-2.0**, basado en `google/siglip2-base-patch16-224` (también Apache-2.0).
- Obligaciones: conservar atribución, aviso de copyright y `LICENSE` originales, e indicar
  cambios. El proyecto no redistribuye pesos dentro del repositorio (se descargan en
  tiempo de ejecución vía `from_pretrained`); el aviso se conserva en la card original.
- Compatible con la licencia MIT del proyecto (permisiva, sin copyleft). Uso comercial
  permitido.

## 11. Disponibilidad MaaS (respaldo externo)

| Campo | Valor |
|---|---|
| Space | [`shoaibliaqat/deepfake-detector-api-v2`](https://huggingface.co/spaces/shoaibliaqat/deepfake-detector-api-v2) |
| Endpoint de imagen | `/predict_image` (devuelve `Verdict` y `Confidence %`) |
| Endpoint de video | `/predict_video` |
| Modo | ZeroGPU; puede requerir `HF_TOKEN` para cuota propia |
| Uso en el proyecto | Respaldo **opt-in** (`--allow-external`), deshabilitado por defecto (FR-011) |

La verificación de conectividad (HTTP 200 y extracción de score en `[0, 1]` sin descarga de
pesos) se ejecuta con `scripts/check_maas.py`; resultado documentado en
[`docs/qa/check-connectivity.md`](./qa/check-connectivity.md).

## 12. Verificación y mantenimiento

- Fijar la revisión del modelo en cada despliegue.
- Ante cualquier cambio de modelo o umbral, recalibrar y volver a evaluar el split congelado.
- Registrar `model_version`, umbral y versión de calibración en cada caso.

## 13. Referencias

- Card del modelo: <https://huggingface.co/king1oo1/deepfake-model>
- Space MaaS: <https://huggingface.co/spaces/shoaibliaqat/deepfake-detector-api-v2>
- `scripts/evaluate.py`, `config/threshold.yaml`, `scripts/benchmark.py`.
- `src/deteccion_imagenes_antifraude/inference.py`, `scoring.py`, `explain.py`, `heatmap.py`.
- [`inventario_licencias.md`](./inventario_licencias.md) y [`uso-cli.md`](./uso-cli.md).
- [`docs/arquitectura-plataforma.md`](./arquitectura-plataforma.md).
