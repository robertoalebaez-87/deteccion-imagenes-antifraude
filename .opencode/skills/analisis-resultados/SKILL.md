---
name: analisis-resultados
description: Analiza los resultados del scoring antifraude (registro auditable .deteccion/audit.jsonl o respuestas de /predict) y produce un informe en Markdown con distribuciones de score, etiquetas, recomendaciones, baja confianza, fuente externa y sensibilidad al umbral. Úsala cuando pidan "analizar resultados", "reporte de predicciones", "resumen de casos evaluados", "métricas del modelo" o revisar el desempeño del clasificador.
---

# Análisis de resultados

Convierte el registro auditable en un informe legible para el analista y el
equipo. No es un panel de métricas del modelo: sin etiquetas reales no hay
exactitud ni ROC que calcular, y este proyecto no las inventa.

## Cuándo usarla

- "Analiza los resultados", "haz un reporte de lo evaluado", "resumen del día".
- Revisar si el umbral τ actual es razonable antes de un piloto.
- Investigar un lote de casos: duplicados, imágenes externas, baja confianza.

## Entradas

| Fuente | Cómo obtenerla |
|---|---|
| Registro auditable | `.deteccion/audit.jsonl` (JSONL, una `Evaluation` por línea) |
| Respuestas puntuales | JSON de `POST /predict` o `/predict/batch` |
| Log del servidor | Salida de uvicorn (no contiene scores; solo peticiones) |

Cada registro tiene: `image_hash`, `label`, `score`, `model_version`,
`threshold`, `source`, `low_confidence`, `recommendation`, `created_at`,
`retention_days`.

## Reglas de interpretación

- `score` es la **probabilidad estimada de imagen sintética** (fake), no un
  riesgo absoluto ni un veredicto de fraude.
- `label` es `fake` si `score >= threshold`, `real` en caso contrario: depende
  del τ aplicado, no del modelo solo.
- `recommendation` solo tiene dos valores: `review_priority` y `standard_flow`.
  No inventes bandas ni niveles intermedios.
- `low_confidence` indica que la probabilidad máxima del modelo quedó bajo
  `confidence_floor` (0.60): el caso merece revisión humana.
- Sin etiquetas reales **no** calcules exactitud, precisión, recall ni ROC.
  Puedes describir distribuciones y sensibilidad al umbral.
- No atribuyas los resultados a fraude real: el modelo prioriza, el analista decide.
- No incluyas rutas absolutas, tokens ni datos personales en el informe.

## Procedimiento

1. Localiza el registro: por defecto `.deteccion/audit.jsonl`; si el usuario da
   otro archivo o un lote de respuestas JSON, normalízalo al mismo esquema.
2. Ejecuta el resumen automático:

   ```bash
   uv run python scripts/analyze_audit.py .deteccion/audit.jsonl
   uv run python scripts/analyze_audit.py .deteccion/audit.jsonl --report docs/reportes/2026-12-05-resumen.md
   ```

3. Revisa los puntos que el script no puede juzgar:
   - **Duplicados por hash**: la misma imagen reevaluada con τ distinto no es
     un caso nuevo; cuéntala una vez al describir el corpus.
   - **Sensibilidad al umbral**: compara cuántos casos cambian de etiqueta con
     τ = 0.3, 0.5, 0.7 (el script muestra el desglose si hay varios τ).
   - **Baja confianza**: si supera ~20% del lote, el modelo no discrimina bien
     esas imágenes; recomienda revisión humana del lote completo.
   - **Fuente externa**: cada caso `external` salió del perímetro; repórtalo.
   - **Errores de lote**: archivos rechazados por formato/tamaño o servicio caído.
4. Redacta el informe con la plantilla de abajo y guárdalo en `docs/reportes/`
   con nombre `AAAA-MM-DD-tema.md` (la carpeta `docs/` está versionada).

## Plantilla del informe

```markdown
# Resumen de resultados · AAAA-MM-DD

**Fuente:** `.deteccion/audit.jsonl` (N registros, M imágenes únicas)
**Modelo(s):** king1oo1/deepfake-model
**τ analizados:** 0.50 (único)

## Distribución de score

| Métrica | Valor |
|---|---|
| Media | 0.00 |
| Mediana | 0.00 |
| Mín / Máx | 0.00 / 0.00 |

## Etiquetas y recomendaciones

- fake: N (x%) · real: M (y%)
- Revisión prioritaria: N · Flujo estándar: M

## Alertas

- Baja confianza: N casos (x%) → revisar manualmente.
- Fuente externa: N casos (la imagen salió del perímetro).
- Duplicados: N hashes repetidos.

## Sensibilidad al umbral

| τ | fake | real |
|---|---|---|
| 0.30 | | |
| 0.50 | | |

## Lectura

- Párrafo con lo que se puede concluir (y lo que NO) de estos datos.
- Próximos pasos concretos (calibrar τ, ampliar muestra, revisar los casos
  de baja confianza, etc.).
```

## Errores comunes

- Tratar `label` como verdad del modelo sin mirar `threshold`.
- Promediar scores de imágenes duplicadas.
- Reportar "precisión" sin etiquetas reales.
- Olvidar que `low_confidence` usa el máximo de las probabilidades, no el score.
