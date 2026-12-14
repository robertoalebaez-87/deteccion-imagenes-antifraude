# Verificación US-08 — Guardian Angel (gga), pruebas y limpieza de ramas

**Fecha:** 2026-12-14
**Ticket:** `TKT-08` · **Prueba:** `TST-08`

## Criterios de aceptación verificados

| Criterio | Evidencia | Estado |
|---|---|---|
| Hooks `pre-commit` y `gga` activos validando `AGENTS.md` y Ruff | `.pre-commit-config.yaml` (hook `gga` en primer lugar + `ruff`/`ruff-format`) y `.gga` (provider/modelo) | ✅ |
| Suite `pytest` (patrón AAA) en verde en GitHub Actions | `uv run pytest -q` → 317 passed, 2 skipped; CI `ci.yml` ejecuta `pytest -m "not e2e"` y E2E aparte | ✅ |
| 0 ramas huérfanas sin fusionar en `main` | ramas locales ya integradas eliminadas; `delete_branch_on_merge` activo en el repositorio | ✅ |

## Notas

- `gga` es una herramienta de sistema (no una dependencia Python): se instala aparte
  (`brew install gentleman-programming/tap/gga` o `bash install.sh`). En CI se omite
  con `SKIP: gga` porque el proveedor de IA no está disponible en los runners.
- La limpieza de ramas se realizó eliminando las ramas locales `docs/alinear-constitucion-informe-m2`,
  `docs/inventario-licencias`, `feat/evaluacion-us06` y `feat/split-dataset` (ya fusionadas
  en `main`). Las ramas remotas no fusionadas pertenecen a PRs abiertos de otros integrantes
  y no se tocan.
- Pendiente de gobernanza (documentado en `docs/auditoria-jan-project-standard.md`, JAN-03):
  habilitar protección de rama sobre `main`.

## Verificación

```bash
uv run pytest -q        # 317 passed, 2 skipped
uv run ruff check .     # All checks passed!
```
