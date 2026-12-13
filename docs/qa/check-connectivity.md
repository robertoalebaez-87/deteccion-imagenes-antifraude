# Verificación de conectividad MaaS — TST-02

> Evidencia de la prueba de conectividad remota del respaldo externo
> (`shoaibliaqat/deepfake-detector-api-v2`) exigida por **US-02**. Ejecutada el
> 2026-12-12 con `scripts/check_maas.py`.

## Resultado

| Verificación | Esperado | Obtenido |
|--------------|----------|----------|
| Conectividad al Space (HTTP) | `HTTP 200` | `HTTP 200` ✅ |
| Extracción de score en `[0, 1]` | `0.0 <= score <= 1.0` | `0.6290` ✅ |
| Sin descarga de pesos del modelo local | no se descargan pesos | confirmado (inferencia vía `gradio_client` contra el Space) ✅ |

## Comando y salida

```bash
uv run python scripts/check_maas.py --image <imagen-sintetica.png>
```

```text
[OK] HTTP 200 — https://shoaibliaqat-deepfake-detector-api-v2.hf.space/gradio_api/info
Loaded as API: https://shoaibliaqat-deepfake-detector-api-v2.hf.space
[OK] Verdict=FAKE Confidence=62.9% -> fake_score=0.6290
```

## Observaciones

- El Space usa **ZeroGPU**; la inferencia anónima puede agotarse. Se recomienda
  exportar `HF_TOKEN` para usar cuota propia en ejecuciones repetidas.
- La prueba usa una imagen sintética de 224×224 generada en memoria (sin datos
  reales), coherente con la regla de *fixtures* sintéticos.
- El endpoint de imagen es `/predict_image` y devuelve un `Verdict` y un
  `Confidence %` que el proyecto normaliza a `fake_score ∈ [0, 1]`.

## Referencias

- Script: [`scripts/check_maas.py`](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/scripts/check_maas.py)
- Model Card: [`docs/model-card.md`](../model-card.md)
- Contrato de respaldo: `specs/001-real-fake-scoring/research.md` (R2)
