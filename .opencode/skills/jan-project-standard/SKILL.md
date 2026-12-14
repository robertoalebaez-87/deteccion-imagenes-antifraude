---
name: jan-project-standard
description: Auditoría de cumplimiento del estándar del curso para proyectos Python con uv (estructura del repositorio, gestión de dependencias, documentación y gobernanza). Úsala cuando pidan "auditar el repositorio contra jan-project-standard", "auditoría de estructura/uv/docs/gobernanza", "verificar el estándar del curso", "revisar cumplimiento del proyecto" o antes de una sustentación. Produce un informe con hallazgos, severidad y remediación, y exige que cada corrección entre con make check en verde.
---

# Estándar del proyecto (jan-project-standard)

Audita el repositorio contra el estándar del curso y deja evidencia de que la
estructura, la gestión de dependencias (`uv`), la documentación y la gobernanza
cumplen las reglas fijadas en `CONSTITUTION.md` y `AGENTS.md`. El objetivo no es
una lista de deseos: cada hallazgo debe ser **verificable**, con **impacto** y una
**prueba/comando** que impida la regresión.

## Cuándo usarla

- Cuando se pida "auditar contra jan-project-standard" o "verificar el estándar".
- Antes de una sustentación, entrega o publicación del repositorio.
- Tras cambios de estructura, migraciones de dependencias o adiciones de gobernanza.
- Como paso previo a cerrar historias de usuario de auditoría/pruebas.

## Áreas de revisión (inventario vivo)

| Área | Qué revisar | Fuente |
|---|---|---|
| **Estructura** | src-layout, separación de capas, `tests/`, `scripts/`, `docs/`, `specs/`, archivos raíz esperados | `CONSTITUTION.md` §4 |
| **uv / dependencias** | `pyproject.toml` + `uv.lock`, `[project]`, `[dependency-groups]`, prohibido `pip`/`requirements.txt`, versiones fijadas | `pyproject.toml`, `uv.lock`, `.python-version` |
| **Docs** | `README.md`, `docs/index.md`, `docs/README.md`, model-card, uso-cli, enlaces sin rotura | `docs/` |
| **Gobernanza** | `CONSTITUTION.md`, `AGENTS.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, plantillas de issue/PR, CI, Dependabot | `.github/` |
| **Calidad** | Ruff (config vs. versión del hook), pre-commit, `make check`, pytest AAA, CI en verde | `.pre-commit-config.yaml`, `Makefile`, `.github/workflows/` |

## Método

1. **Inventario**: enumera archivos esperados vs. presentes (raíz, `.github/`,
   `docs/`, `tests/`, `src/`, `specs/`, `.opencode/`).
2. **Estructura**: verifica el src-layout y la separación de capas declarada en
   `CONSTITUTION.md` §4-§5 (ninguna capa externa importa `api`; el dominio no
   importa FastAPI ni SQLite).
3. **uv**: confirma `pyproject.toml` + `uv.lock` versionados, sin `pip` ni
   `requirements.txt`, y que el hook de `uv`/`ruff` en `.pre-commit-config.yaml`
   coincide con la versión resuelta en `uv.lock` (drift de versión).
4. **Docs**: revisa que `README.md`, `docs/index.md` y `docs/README.md` existan,
   que cada documento citado exista y que los enlaces internos no apunten a rutas
   borradas.
5. **Gobernanza**: confirma los archivos de gobernanza y que `CONSTITUTION.md` no
   tenga pendientes (`[ ]`) desactualizados en §10.
6. **Clasifica** cada hallazgo con la escala de severidad; descarta falsos
   positivos con evidencia (archivo + línea).
7. **Corrige** lo crítico/alto en el mismo ciclo; documenta lo aceptado.
8. **Fija** cada corrección con `make check` en verde y actualiza el informe.

### Comandos de apoyo

```bash
uv sync                          # entorno y lockfile determinista
uv run ruff check .              # lint
uv run ruff format --check .     # formato
uv run pytest -q                 # pruebas
git ls-files                     # qué está versionado
```

## Escala de severidad

| Nivel | Criterio | Plazo |
|---|---|---|
| Crítica | Rompe CI, versiona secretos, rompe el estándar de `uv` | inmediato |
| Alta | Drift de versiones de hooks, enlaces de docs rotos, gobernanza desactualizada | antes de entregar |
| Media | Convenciones incumplidas sin impacto funcional | siguiente ciclo |
| Baja | Cosméticos, higiene, documentación incompleta | cuando se toque el área |

## Reglas duras

- No versiones secretos, datos pesados ni artefactos: verifica contra `.gitignore`.
- Un hallazgo sin evidencia (archivo + línea) es una hipótesis: márcalo o descártalo.
- Toda remediación entra con su prueba o con `make check` en verde.
- No edites `uv.lock` a mano: usa `uv add` / `uv sync`.

## Plantilla del informe (`docs/auditoria-jan-project-standard.md`)

```markdown
# Auditoría jan-project-standard · AAAA-MM-DD

**Alcance:** estructura, uv, docs y gobernanza.
**Método:** inventario + revisión estática + make check.

## Resumen

| Área | Hallazgos | Estado |
|---|---|---|
| Estructura | 0 | conforme |
| uv / dependencias | 0 | conforme |
| Docs | 0 | conforme |
| Gobernanza | 0 | conforme |

## Hallazgos

### JAN-01 · <título> · <severidad>

- **Dónde:** `archivo:línea`
- **Evidencia:** fragmento o comando que lo demuestra.
- **Impacto:** consecuencia concreta.
- **Remediación:** cambio aplicado o propuesto.
- **Verificación:** comando o prueba.
- **Estado:** corregido / abierto / aceptado.

## Verificación

- `uv run ruff check .` → OK
- `uv run pytest -q` → N passed
```

## Errores comunes

- Reportar "falta X" sin comprobar que el archivo realmente no existe.
- Confundir drift de Ruff/uv en hooks con una violación del código.
- Marcar como pendiente un ítem de `CONSTITUTION.md` §10 que ya está implementado.
- Editar `uv.lock` a mano en lugar de `uv sync`/`uv add`.
