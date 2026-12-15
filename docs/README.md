---
title: Índice de documentación
layout: default
---

# Documentación

> 🌐 Sitio publicado: <https://robertoalebaez-87.github.io/deteccion-imagenes-antifraude/>
> 🏠 Portada del sitio: [`index.md`](./index.md)

Carpeta de documentación del proyecto. Convenciones sugeridas:

| Carpeta | Contenido |
|---------|-----------|
| `adr/` | *Architecture Decision Records*: decisiones grandes con contexto y consecuencias. |
| `spikes/` | Investigaciones técnicas acotadas (pregunta, timebox, hallazgo). |
| `research/` | Notas de investigación y comparativas. |

> El historial de decisiones resumido vive en
> [`CONSTITUTION.md`](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/CONSTITUTION.md); los ADR entran en detalle cuando la decisión
> lo amerita.

Documentos de referencia:

- [`index.md`](./index.md): portada del sitio publicado en GitHub Pages.
- [`arquitectura.html`](./arquitectura.html): diagrama interactivo de arquitectura
  (autocontenido, generado con Archify desde `arquitectura.json`).
- [`arquitectura-plataforma.md`](./arquitectura-plataforma.md): capas, API, roles, flujo
  de análisis y despliegue de la plataforma.
- [`DOCUMENTACION_COMPLETA_PROYECTO_ANTIFRAUDE.md`](./DOCUMENTACION_COMPLETA_PROYECTO_ANTIFRAUDE.md):
  documento funcional y técnico completo: requerimientos RF/RNF, módulos, perspectiva del
  usuario, modelo de datos, roles, flujo del caso y limitaciones.
- [`qa/evaluacion-forense.md`](./qa/evaluacion-forense.md): evaluación de QA con
  Chromium/Playwright, hallazgos corregidos y pruebas que los fijan.
- [`uso-cli.md`](./uso-cli.md): uso del comando `deteccion-imagenes-antifraude`.
- [`dataset-referencia.md`](./dataset-referencia.md): procedencia del dataset.
- [`inventario_licencias.md`](./inventario_licencias.md): licencias del modelo base y del
  dataset, y cumplimiento de privacidad (Ley 1581 de 2012).
- [`model-card.md`](./model-card.md): ficha técnica del modelo base (`king1oo1/deepfake-model`)
  y disponibilidad MaaS.
- [`qa/check-connectivity.md`](./qa/check-connectivity.md): evidencia de conectividad remota
  (TST-02).

Reglas:

- Un documento, un tema.
- Fechas en ISO (`AAAA-MM-DD`).
- Enlaza cada documento desde la constitución o el README cuando sea relevante.
- No subas datos sensibles ni personales reales (usa *fixtures* sintéticos).
