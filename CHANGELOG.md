# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el
versionado se adhiere a [Versionado Semántico](https://semver.org/lang/es/).

## [Unreleased]

## [0.2.0] - 2026-12-13

### Añadido

- Sitio de documentación publicado en GitHub Pages
  (<https://robertoalebaez-87.github.io/deteccion-imagenes-antifraude/>) con flujo de
  despliegue automatizado por GitHub Actions y Jekyll.
- Diagrama de arquitectura interactivo autocontenido (`docs/arquitectura.html`) generado
  con Archify a partir de `docs/arquitectura.json`.
- API `/api/v1` con contrato delgado de predicción (`PrediccionResponse`) y salud
  tipada (`SaludResponse`), manteniendo `/api` por compatibilidad.
- Demo de Streamlit (`streamlit_app.py`, `make demo`) que consume
  `POST /api/v1/predict`.
- Pruebas de contrato v1 (salud, predicción, autenticación, tau y OpenAPI).

## [0.1.0] - 2026-12-13

Primera versión funcional de la plataforma de detección de imágenes Real/Fake con
score auditable y revisión humana.

### Añadido

- Motor de inferencia con cliente remoto MaaS (`maas.py`) sin dependencias de
  `torch`, con timeout controlado y normalización del score a `[0, 1]`.
- API REST auditable con FastAPI: endpoints de análisis, casos, auditoría y salud,
  documentados en OpenAPI.
- Plataforma operativa con casos, historial inmutable, roles y permisos, reportes
  PDF, envío por correo SMTP y trazabilidad de cada decisión.
- SPA responsive (vistas de Tablero, Analizar, Casos, Auditoría, Equipo, Sistema e
  Inteligencia) con modo claro/oscuro y navegación móvil.
- Tableros de BI y analítica: resumen ejecutivo, operación, riesgo, modelo,
  tendencias, línea de tiempo y explorador avanzado.
- Estandarización y split 50/50 del dataset Real/Fake con manifiesto de hashes
  SHA-256, calibración de umbral y evaluación sobre test congelado.
- Model Card y documentación de arquitectura, contratos de API y alcance MaaS.

### Infraestructura

- Gestión de dependencias y entornos con `uv`.
- Calidad automatizada con Ruff, pre-commit y pruebas `pytest` (unitarias + E2E con
  Playwright/Chromium).
- CI en GitHub Actions con jobs de calidad y E2E, Dependabot y protección de rama.
- Gobernanza: `CONSTITUTION.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` y
  `SECURITY.md`.

[Unreleased]: https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/releases/tag/v0.1.0
