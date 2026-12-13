# Model card · Detección de imágenes Real/Fake

> Documento vivo. Solo declara lo que está medido o verificado en el repositorio;
> las métricas pendientes se marcan como tales y no se inventan.

## Identidad

| Campo | Valor |
|---|---|
| Modelo base | `king1oo1/deepfake-model` |
| Revisión fijada | `d0bb73205003d6b4c5a312d071e12304ef819111` (`DETECCION_MODEL_REVISION`) |
| Licencia del modelo | Apache-2.0 (según el proyecto original) |
| Arquitectura | Vision transformer tipo SigLIP (`transformers` + PyTorch) |
| Entrada | Imagen RGB procesada por `AutoImageProcessor` |
| Salida | Clases Real/Fake; el score es la probabilidad agregada de “fake” |
| Uso en la plataforma | Priorización de casos; **no** emite veredicto de fraude |

## Uso previsto

- Apoyar la revisión humana en procesos antifraude, priorizando imágenes con mayor probabilidad de
  síntesis o manipulación.
- Servir como evidencia contextual junto con metadatos, forense digital, Grad-CAM, hashes y el
  historial auditable del caso.

## Fuera de alcance

- No es un peritaje forense ni una prueba de culpabilidad.
- No verifica identidad, no localiza rostros y no compara personas.
- No detecta todos los tipos de manipulación (por ejemplo, retoque local sutil, documentos
  alterados o ataques adversariales).
- No sustituye la decisión del analista, del supervisor ni del auditor.

## Datos de entrenamiento

No están disponibles en este repositorio: el modelo fue entrenado por un tercero. La plataforma no
declara composición, edades, géneros, equipos ni población de origen. Por eso no se afirma que
generalice a documentos, rostros, capturas o dominios distintos de los usados en su entrenamiento.

## Métricas y calibración

**Pendientes de publicación.** El repositorio incluye el arnés, no los resultados:

- `scripts/evaluate.py` calibra el umbral **solo** sobre `val` buscando `Recall Fake >= 0.70` y
  `FPR Real <= 0.05`, y evalúa `test` una sola vez en `reports/test_frozen.json`.
- Requiere `data/splits_manifest.json` (no versionado) y un archivo de scores
  (`--scores` o proveedor inyectable).
- `config/threshold.yaml` contiene el umbral vigente y los metadatos de calibración.
- `scripts/benchmark.py` mide latencia p95 y capacidad diaria.

No se debe presentar una sensibilidad, especificidad, AUC o exactitud hasta que
`reports/test_frozen.json` esté publicado y revisado.

## Decisión operativa

- `score = P(fake)` agregada de las etiquetas del modelo.
- `label = fake` si `score >= tau` (por defecto `0.5`).
- `low_confidence = max(probabilidad) < 0.6`.
- La **decisión del caso** (Real/Fake) es humana y se guarda aparte del resultado del modelo.
- La prioridad de revisión combina score, umbral y baja confianza.

## Explicabilidad

Grad-CAM sobre la última capa del encoder visual, con respaldo por gradiente de píxeles. El mapa
resalta atención del modelo, **no** una lesión ni una prueba de manipulación. La UI muestra el mapa
de calor, las regiones de mayor atención y un resumen por regiones.

## Limitaciones conocidas

- Probabilidad global de la imagen completa; no señala artefactos concretos.
- Sensible a compresión, redimensionado, recapturas y dominios distintos al entrenamiento.
- La calibración y las métricas por subgrupo están pendientes.
- El respaldo externo opcional (`gradio-client`, extra `external`) usa otro modelo y otra
  distribución; debe analizarse por separado (`source=external`).

## Privacidad y seguridad

- La evidencia se guarda localmente en `.deteccion/` con rutas relativas controladas.
- La imagen puede contener datos personales: aplicar retención, cifrado y control de acceso.
- El fallback externo está desactivado por defecto; si se habilita, la imagen sale del equipo.
- Los reportes y exportaciones contienen datos del caso: tratarlos como confidenciales.

## Verificación y mantenimiento

- Fijar la revisión del modelo en cada despliegue.
- Ante cualquier cambio de modelo o umbral, recalibrar y volver a evaluar el split congelado.
- Registrar `model_version`, umbral y versión de calibración en cada caso.

## Referencias

- `scripts/evaluate.py`, `config/threshold.yaml`, `scripts/benchmark.py`.
- `src/deteccion_imagenes_antifraude/inference.py`, `scoring.py`, `explain.py`, `heatmap.py`.
- `docs/arquitectura-plataforma.md`.
