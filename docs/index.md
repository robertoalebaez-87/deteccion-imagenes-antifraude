---
title: Documentación
---

# Detección de Imágenes Antifraude

Plataforma en Python que clasifica imágenes como **reales** o **falsas** y entrega un
**score auditable** para **priorizar la revisión humana** en procesos antifraude. No emite
un veredicto automático: el analista conserva la decisión final.

> 📘 La fuente única de verdad del proyecto es el
> [CONSTITUTION.md](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/CONSTITUTION.md).

## 🗺️ Arquitectura interactiva

Explora el mapa completo de la plataforma (capas, persistencia, auditoría e integraciones
externas) en el diagrama autocontenido generado con Archify:

- 👉 [Abrir el diagrama de arquitectura](arquitectura.html)

También puedes consultar la descripción detallada por capas:

- [Arquitectura de la plataforma](arquitectura-plataforma.md): capas, API, roles, flujo de
  análisis y despliegue.

## 🚀 Primeros pasos

```bash
git clone git@github.com:robertoalebaez-87/deteccion-imagenes-antifraude.git
cd deteccion-imagenes-antifraude
uv sync
make serve   # http://127.0.0.1:8000
```

Credenciales iniciales: `admin@antifraude.local` / `Antifraude2026!` (cámbiala al ingresar).
Toda la gestión de dependencias y entornos pasa por `uv`; `pip` y `requirements.txt` están
prohibidos.

## 📚 Documentación técnica

- [Índice de documentación](README.md): convenciones y reglas de la carpeta `docs/`.
- [Documentación completa del proyecto](DOCUMENTACION_COMPLETA_PROYECTO_ANTIFRAUDE.md):
  requerimientos funcionales y no funcionales, módulos y lectura para audiencias no técnicas.
- [Uso de la CLI](uso-cli.md): evaluación de imágenes y salida auditable.
- [Model card](model-card.md): ficha técnica del modelo base y disponibilidad MaaS.
- [Conjunto de referencia](dataset-referencia.md): procedencia y exactitud (SC-004).
- [Inventario de licencias](inventario_licencias.md): licencias y privacidad (Ley 1581 de 2012).

## 🔍 Calidad y seguridad

- [Evaluación forense de QA](qa/evaluacion-forense.md): hallazgos corregidos y pruebas que
  los fijan.
- [Auditoría de seguridad](seguridad/2026-12-08-auditoria.md): riesgos, controles y
  remediación.
- [Verificación de conectividad MaaS](qa/check-connectivity.md): evidencia remota (TST-02).

## 🔗 Enlaces del proyecto

- [Repositorio en GitHub](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude)
- [Guía de contribución](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/CONTRIBUTING.md)
- [Política de seguridad](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/SECURITY.md)
- [Registro de cambios](https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/blob/main/CHANGELOG.md)
