<!--
Sync Impact Report
- Version change: 1.0.0 → 1.0.1
- Modified principles: none
- Added sections: none
- Removed sections: none
- Follow-up TODOs: none
- Notes: PATCH — se documentan decisiones de implementación del MVP (CLI text/json,
  registro JSONL con fsync, respaldo externo opt-in, precedencia de configuración) sin
  cambiar principios ni gobernanza.
-->

# Deteccion Imagenes Antifraude Constitution

## Core Principles

### I. Human-in-the-Loop, nunca veredicto automático
Toda inferencia produce un **score auditable** que **prioriza la revisión humana**; el sistema
**MUST NOT** emitir una decisión final de fraude ni disparar acciones irreversibles (bloqueo,
sanción o borrado). El analista conserva siempre la decisión final.

**Rationale**: reduce falsos positivos y mantiene la responsabilidad en una persona, que es el
requisito central del caso de uso antifraude.

### II. Trazabilidad total por inferencia
Cada resultado **MUST** persistirse con metadatos que permitan auditarlo: hash de la imagen,
versión del modelo, umbral aplicado y marca de tiempo (timestamp). Un resultado sin estos datos
se considera inválido.

**Rationale**: un score solo es confiable si puede reconstruirse y explicarse a posteriori.

### III. Score calibrado en [0, 1]
Toda inferencia **MUST** devolver un `score` numérico en el rango `[0, 1]`, junto con la
etiqueta (`real`/`fake`) y la versión del modelo. **MUST NOT** devolverse únicamente un booleano.
Los umbrales de decisión **MUST** ser configurables y quedar registrados.

**Rationale**: el score es la unidad auditable; el umbral es una política, no un hecho del modelo.

### IV. Calidad automatizada y reproducible
El entorno y las dependencias **MUST** gestionarse exclusivamente con `uv`; `pip` y
`requirements.txt` están **prohibidos**. El estilo **MUST** cumplirse vía Ruff (`line-length = 100`,
comillas dobles) y las pruebas **MUST** ejecutarse con `pytest` siguiendo el patrón AAA
(*Arrange · Act · Assert*). Todo cambio **MUST** pasar `make check` antes de fusionarse.

**Rationale**: reproducibilidad y verificación automática son la base para confiar en un artefacto
antifraude.

### V. Simplicidad y alcance acotado (YAGNI)
Se parte de un modelo preentrenado; el entrenamiento a gran escala, la detección de video/audio y
la interfaz web de revisión están **fuera de alcance** hasta que se justifiquen. La complejidad
**MUST** justificarse y toda funcionalidad nueva **MUST** entregar valor verificable de forma
independiente.

**Rationale**: evitar sobreingeniería y mantener el foco en el MVP auditable.

## Restricted Stack & Constraints

| Categoría | Tecnología |
|-----------|------------|
| Lenguaje | Python 3.13+ |
| Entornos y dependencias | `uv` (obligatorio) |
| Build backend | `uv_build` (src-layout) |
| Paquete | `deteccion_imagenes_antifraude` |
| Testing | `pytest` |
| Lint / Formato | Ruff (`line-length = 100`, comillas dobles) |
| Pre-commit | `pre-commit` |
| CI/CD | GitHub Actions |

Restricciones duras:

- **MUST** usar `uv` para entornos y dependencias; **MUST NOT** usar `pip` ni `requirements.txt`.
- Los datos de entrada **MUST NOT** versionarse; las pruebas **MUST** usar *fixtures* sintéticos.
- UI, comentarios y commits **MUST** ir en español; los identificadores de código en inglés.
- Las dependencias nuevas **MUST** añadirse con `uv add` / `uv add --dev`, nunca editando `uv.lock`
  a mano.

## Development Workflow & Quality Gates

- **Ramas**: `feat/...`, `fix/...`, `docs/...`, `refactor/...`, `test/...`, `chore/...`; integración
  vía Pull Request.
- **Commits**: Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `style:`, `test:`,
  `chore:`).
- **Puertas de calidad**: lint + formato + pruebas (`make check`) y hooks de pre-commit
  **MUST** pasar; la CI **MUST** estar en verde antes de fusionar. `--no-verify` está prohibido
  salvo causa justificada y documentada.
- **Sincronización documental**: ante cambios arquitectónicos, tecnológicos o de proceso, tanto
  `CONSTITUTION.md` (raíz) como este documento **MUST** actualizarse en el mismo commit.

## Notas de implementación del MVP

- CLI `deteccion-imagenes-antifraude evaluate IMAGE` con salida `text` (por defecto) y `json`
  conforme a `specs/001-real-fake-scoring/contracts/result.schema.json`.
- Códigos de salida: `0` éxito, `2` entrada inválida, `3` fuentes no disponibles, `4` error de
  configuración. Con `--format json` los errores van a stderr.
- Registro auditable JSONL *append-only* con `flush` + `fsync` antes de reportar; la lectura
  reconstruye `Evaluacion` y tolera líneas truncadas o inválidas.
- Respaldo externo **opt-in** (`--allow-external` o `external_fallback = true`); por defecto no se
  contacta ninguna fuente externa.
- Configuración con precedencia CLI > entorno > TOML > defaults (`threshold = 0.5`,
  `confidence_floor = 0.60`, `retention_days = 365`).

## Governance

Esta constitución prevalece sobre cualquier otra práctica o documento. Las enmiendas **MUST**
tramitarse vía Pull Request con su justificación, y **MUST** actualizar la versión según
versionado semántico:

- **MAJOR**: eliminación o redefinición incompatible de principios o gobernanza.
- **MINOR**: nuevo principio o sección, o guía materialmente ampliada.
- **PATCH**: aclaraciones y correcciones sin cambio semántico.

Toda revisión de PR **MUST** verificar el cumplimiento de estos principios. La complejidad
adicional **MUST** justificarse por escrito. Para guía de desarrollo en tiempo de ejecución, se
usa `AGENTS.md` y `CONSTITUTION.md` (raíz) como referencia operativa.

**Version**: 1.0.1 | **Ratified**: 2026-11-30 | **Last Amended**: 2026-12-04
