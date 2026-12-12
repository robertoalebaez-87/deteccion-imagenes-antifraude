# AGENTS — Deteccion Imagenes Antifraude

> Contexto del proyecto para sesiones con asistentes LLM (OpenCode, Antigravity,
> GitHub Copilot CLI, Claude Code, etc.). Trackeado al repositorio.

## Proyecto

Proyecto para reconocimiento de imagenes Real/Fake, que entrega un score auditable con revision humana en antifraude

> 📘 La verdad técnica central —propósito, stack, estructura, convenciones, decisiones y
> flujo de trabajo— vive en [`CONSTITUTION.md`](./CONSTITUTION.md). **Léela antes de
> operar.** Ante cualquier cambio arquitectónico, tecnológico o de proceso, actualízala
> en el mismo commit.

---

## Flujo Diario (commit + push)

```bash
# 1. Ver cambios
git status

# 2. Verificación completa (lint + formato + pruebas)
make check

# 3. Agregar y commitear (los hooks de pre-commit se ejecutan solos)
git add -A
git commit -m "tipo: mensaje descriptivo"

# 4. Subir a GitHub
git push
```

**Convención de commits:** [Conventional Commits](https://www.conventionalcommits.org/):

- `feat:` — nueva funcionalidad
- `fix:` — corrección de bug
- `docs:` — documentación
- `refactor:` — refactorización
- `style:` — formato, linting (sin cambio de lógica)
- `test:` — pruebas
- `chore:` — mantenimiento o configuración

---

## Comandos del proyecto (`make`)

```bash
make help      # lista los objetivos disponibles
make dev       # entornos + hooks de pre-commit
make check     # lint + formato + pruebas
make lint      # Ruff (lint)
make format    # Ruff (formato)
make test      # pytest
make test-e2e  # pruebas E2E de la SPA (Chromium/Playwright)
make serve     # plataforma web en http://127.0.0.1:8000
make dataset   # estandariza y divide Real/Fake en validación/test
make evaluate  # calibra el umbral en validación y evalúa test (SCORES=...)
```

> ⚠️ **Regla dura:** toda gestión de dependencias y entornos pasa por `uv`. Está
> **prohibido** `pip` y `requirements.txt`.

---

## Revisión de código con IA: GGA

El hook `gga` (Gentleman Guardian Angel) se ejecuta **antes** que el resto de hooks
de pre-commit y revisa los archivos *staged* (`.py`, `.toml`, `.yaml`, `.yml`) contra
las reglas de este archivo. Si detecta violaciones, bloquea el commit.

```bash
gga version      # GGA debe estar instalado (v2.10.1+)
gga run          # revisa manualmente lo que está staged
gga run --no-cache   # ignora la caché de archivos ya aprobados
```

- **Requisito local:** GGA es una herramienta de sistema (no una dependencia Python).
  Instalación: `brew install gentleman-programming/tap/gga` o clonar
  <https://github.com/Gentleman-Programming/gentleman-guardian-angel> y ejecutar
  `bash install.sh`. En Windows requiere **Git Bash** y `gga` en el `PATH`.
- **Configuración:** `.gga` (provider y modelo). El estándar revisado es `AGENTS.md`.
- **Agente:** `.opencode/agents/gga-reviewer.md` limita la revisión a una sola
  respuesta sin herramientas, para que la línea `STATUS:` quede al inicio.
- **Modo actual:** `STRICT_MODE="false"` en `.gga` — si el proveedor falla (cuota,
  red, timeout) o la respuesta es ambigua, el commit continúa con advertencia; solo
  un `STATUS: FAILED` explícito lo bloquea. Cambia a `"true"` para máximo rigor.
- Si no tienes GGA instalado, retira temporalmente el bloque `repo: local` del
  `.pre-commit-config.yaml`; no uses `--no-verify` (prohibido por `CONSTITUTION.md`).

---

## Búsqueda de código: `tgrep`

Si [`tgrep`](https://github.com/microsoft/tgrep) está instalado, úsalo para búsquedas de
código en lugar de `grep` o `find` (índice de trigramas en `.tgrep/`, ignorado por Git):

```bash
tgrep -- "patrón" .            # búsqueda regex (usa -- antes del patrón)
tgrep -F -- "simbolo" .        # coincidencia literal
tgrep -t py -- "def " .        # filtrar por tipo de archivo
tgrep -g "src/**" -- "kw" .    # filtrar por ruta
tgrep -l -- "import torch" .   # listar archivos coincidentes
tgrep index .                  # (re)indexar
```

En OpenCode la preferencia se aplica automáticamente mediante la regla
[`.opencode/rules/tgrep.md`](./.opencode/rules/tgrep.md).

---

## Estructura y convenciones

- `src/deteccion_imagenes_antifraude/` — código del paquete (src-layout).
  - `api/` — FastAPI (routers, DTOs, dependencias).
  - `domain/` — entidades, permisos, detectores y errores.
  - `repositories/` — acceso a SQLite.
  - `services/` — casos de uso (análisis, auth, casos, reportes, tablero).
  - `infrastructure/` — evidencia y correo SMTP.
  - `db/` — conexión y migraciones SQL versionadas.
  - `web/` — SPA vanilla (HTML, CSS, JS).
- `tests/` — pruebas con `pytest` (patrón AAA).
- `docs/` — documentación, ADRs y notas de investigación.
- `docs/arquitectura-plataforma.md` — capas, API, roles y flujo de la plataforma.
- `CONSTITUTION.md` — fuente única de verdad.
- Estilo impuesto por **Ruff** (`line-length = 100`, comillas dobles).
- Idioma: UI, comentarios y commits en español; identificadores en inglés.
