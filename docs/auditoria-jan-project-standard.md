# Auditoría jan-project-standard · 2026-12-14

**Alcance:** estructura, uv, docs y gobernanza.
**Método:** inventario de archivos + revisión estática + verificación de consistencia
(versiones de hooks vs. `uv.lock`, pendientes de `CONSTITUTION.md`, enlaces de docs).

## Resumen

| Área | Hallazgos | Estado |
|---|---|---|
| Estructura | 0 | conforme |
| uv / dependencias | 1 | drift de Ruff en hook |
| Docs | 0 | conforme |
| Gobernanza | 2 | pendientes desactualizados + protección de rama |

## Hallazgos

### JAN-01 · Drift de versión de Ruff entre `uv.lock` y el hook de pre-commit · Alta

- **Dónde:** `.pre-commit-config.yaml:47` (`ruff-pre-commit` rev `v0.17.6`) vs.
  `uv.lock:3027` (`ruff == 0.17.7`).
- **Evidencia:** Dependabot subió Ruff a `0.17.7` (PR #54) y actualizó `pyproject.toml`
  + `uv.lock`, pero el hook de pre-commit quedó fijado en `v0.17.6`.
- **Impacto:** el hook `pre-commit` ejecuta una versión de Ruff distinta a la que
  resuelve `uv` en local y en CI, lo que produce discrepancias de lint/formato entre
  desarrolladores y runners.
- **Remediación:** alinear el `rev` de `ruff-pre-commit` a `v0.17.7`.
- **Verificación:** `uv run pre-commit run ruff --all-files` y `uv run ruff check .`.
- **Estado:** corregido.

### JAN-02 · Pendientes de `CONSTITUTION.md` §10 desactualizados · Media

- **Dónde:** `CONSTITUTION.md:289-290`.
- **Evidencia:** el ítem "Generar el diagrama de arquitectura con Archify
  (`docs/arquitectura.*`)" sigue en `[ ]`, pero `docs/arquitectura.html` y
  `docs/arquitectura.json` ya existen (generados por Archify). El ítem "Publicar en
  GitHub y proteger `main`" está parcialmente cumplido: GitHub Pages ya publica el
  sitio, pero `main` aún no tiene regla de protección (la API de branch protection
  devuelve 404).
- **Impacto:** la fuente de verdad (§10) no refleja el estado real del proyecto, lo que
  puede desinformar a revisores y al equipo en la sustentación.
- **Remediación:** marcar como completado el diagrama de arquitectura y dejar explícito
  el estado de la protección de `main`.
- **Verificación:** `git ls-files docs/arquitectura.*`.
- **Estado:** corregido (parcial; la protección de rama queda documentada como pendiente
  de habilitar con dueño).

### JAN-03 · `main` sin regla de protección de rama · Media

- **Dónde:** configuración del repositorio (no versionable en un archivo).
- **Evidencia:** `GET /repos/.../branches/main/protection` → HTTP 404 (sin regla).
- **Impacto:** `main` acepta pushes directos sin revisión, lo que debilita la regla de
  gobernanza "no trabajar directamente sobre `main`" y el borrado automático de ramas
  tras merge.
- **Remediación:** habilitar branch protection sobre `main` (require PR, checks de CI en
  verde) y confirmar `delete_branch_on_merge` (ya activo).
- **Verificación:** panel de Settings → Branches del repositorio.
- **Estado:** abierto (requiere permisos de administrador; documentado como acción
  pendiente).

## Verificación

- `uv run ruff check .` → `All checks passed!`
- `uv run pytest -q` → 317 passed, 2 skipped.
- `uv run pre-commit run ruff --all-files` → conforme tras JAN-01.
