---
name: seguridad-aplicacion
description: Auditoría de seguridad de la plataforma antifraude (FastAPI + SPA + SQLite + Playwright). Úsala cuando pidan "revisa la seguridad", "auditoría de seguridad", "busca vulnerabilidades", "endurece la aplicación", "OWASP", "análisis de riesgos" o antes de exponer el despliegue fuera de la red local. Produce hallazgos con severidad, evidencia y remediación, y fija cada corrección con una prueba.
---

# Seguridad de la aplicación

Auditoría defensiva del perímetro HTTP, la sesión, la ingesta de evidencia y la
trazabilidad. El objetivo no es una lista de deseos: cada hallazgo debe tener
**evidencia reproducible**, **impacto concreto** y una **prueba** que impida la
regresión.

## Cuándo usarla

- Antes de exponer la plataforma fuera de `127.0.0.1` o de un piloto interno.
- Tras añadir endpoints, roles, permisos, subida de archivos o reportes.
- Cuando se pida "auditoría de seguridad", "busca vulnerabilidades" o "endurece".
- Como paso previo a un pentest externo: esta skill deja el terreno preparado.

## Modelo de amenazas (contexto del producto)

| Activo | Por qué importa |
|---|---|
| Imagen original y mapa de calor | Dato del cliente; puede contener PII, documentos o rostros |
| Score y explicación | Influye en decisiones humanas; su integridad es auditable |
| Historial (`audit.jsonl` + SQLite) | Prueba de quién hizo qué; su manipulación destruye la confianza |
| Credenciales y JWT | Acceso a evidencia y a decisiones de casos |
| Correo SMTP | Exfiltración de evidencia y suplantación del remitente |

Adversarios plausibles: usuario autenticado con rol bajo (analista/auditor),
atacante en la red con acceso al puerto, y cliente web comprometido (XSS/CSRF).
No asumas un atacante con acceso al host: si lo tiene, el perímetro ya cayó.

## Superficie a revisar (inventario vivo)

| Área | Archivos clave |
|---|---|
| Sesión y contraseñas | `infrastructure/security.py`, `services/auth_service.py`, `api/routers/auth.py` |
| Autorización | `domain/permissions.py`, `api/deps.py`, `services/case_service.py` |
| Ingesta | `api/uploads.py`, `services/analysis_service.py`, `audit.py`, `infrastructure/storage.py` |
| Cabeceras y CORS | `api/security_headers.py`, `api/app.py` |
| Reportes y correo | `services/report_service.py`, `infrastructure/mailer.py`, `report.py` |
| Persistencia | `db/database.py`, `db/migrations/*.sql`, `repositories/*.py` |
| Interfaz | `web/js/**`, `web/index.html`, `web/styles.css` |
| Configuración | `settings.py`, `.env`, `pyproject.toml`, `uv.lock` |

## Método

1. **Inventario**: enumera rutas (`/api/openapi.json`), roles y permisos; marca
   cuáles son públicas, autenticadas y con escritura.
2. **Revisión estática** dirigida: lee cada archivo de la superficie buscando los
   patrones de la tabla de abajo. No revises "todo": prioriza lo que toca datos,
   dinero o decisiones.
3. **Prueba dinámica local**: levanta la app con `uv run uvicorn` contra una base
   temporal y verifica con `httpx`/`curl` y Playwright. Nunca contra producción.
4. **Clasifica** cada hallazgo con la escala de severidad y descarta falsos
   positivos con evidencia (código o respuesta HTTP).
5. **Corrige** lo crítico y alto en el mismo ciclo; deja lo aceptado documentado
   como riesgo residual con su mitigación.
6. **Fija** cada corrección con una prueba (`tests/`) y actualiza el informe.

### Patrones que debes buscar

- **Inyección**: SQL concatenado (debe ser `?`), comandos de shell, plantillas,
  rutas de archivo construidas con entrada del usuario, cabeceras de correo.
- **Autorización**: endpoint sin `require(...)`, permiso comprobado solo en la UI,
  IDOR (leer un caso ajeno), escalada de rol, auditor con escritura.
- **Sesión**: algoritmo/claims del JWT, expiración, revocación, cookie
  (`HttpOnly`, `Secure`, `SameSite`), fijación de sesión, rate limit y su memoria.
- **Ingesta**: tamaño real, *magic bytes* vs. extensión, bombas de descompresión
  (píxeles, no bytes), formatos permitidos por Pillow, nombre de archivo.
- **Salida**: XSS en la SPA (todo dato dinámico pasa por `esc`), CSV injection,
  fugas de `details` internos, mensajes de error con rutas o secretos.
- **Transporte**: CSP, HSTS, `X-Frame-Options`, `nosniff`, CORS con credenciales.
- **Secretos**: JWT en claro, permisos del archivo de secreto, credenciales por
  defecto, `.env` versionado, logs con tokens.

### Comandos de apoyo

```bash
uv run pytest -q                      # estado base
uvx bandit -r src -q                  # patrones inseguros (si hay red)
uvx pip-audit                         # CVEs de dependencias (si hay red)
uv run python - <<'PY'                # inventario rápido de rutas
from deteccion_imagenes_antifraude.api.app import create_app
app = create_app()
for route in app.routes:
    print(sorted(getattr(route, "methods", []) or []), route.path)
PY
```

## Escala de severidad

| Nivel | Criterio | Plazo |
|---|---|---|
| Crítica | Ejecución remota, bypass de autenticación, acceso a toda la evidencia | inmediato |
| Alta | Escalada de privilegios, XSS almacenado, SSRF, fuga de datos sensibles | antes de exponer |
| Media | DoS sostenible, CSRF sin mitigar, información interna expuesta | siguiente ciclo |
| Baja | Endurecimiento, higiene de cabeceras, mensajes genéricos | cuando se toque el área |
| Aceptada | Riesgo conocido con mitigación y dueño | documentar y revisar |

## Reglas duras

- No ejecutes pruebas destructivas ni de carga contra entornos compartidos.
- No incluyas secretos, tokens, rutas absolutas ni PII en el informe: cita el
  archivo y la línea, no el valor.
- Un hallazgo sin reproducción es una hipótesis: márcalo como tal o descártalo.
- No "arregles" ocultando el botón: el servidor debe negar la operación.
- Toda corrección entra con prueba y con la fila del informe actualizada.

## Plantilla del informe (`docs/seguridad/AAAA-MM-DD-auditoria.md`)

```markdown
# Auditoría de seguridad · AAAA-MM-DD

**Alcance:** rutas, roles, ingesta, sesión y persistencia.
**Método:** revisión estática + pruebas locales con uvicorn efímero.

## Resumen

| Severidad | Abiertos | Corregidos | Aceptados |
|---|---|---|---|
| Crítica | 0 | 0 | 0 |
| Alta | 0 | 0 | 0 |
| Media | 0 | 0 | 0 |
| Baja | 0 | 0 | 0 |

## Hallazgos

### SEC-01 · <título> · <severidad>

- **Dónde:** `archivo.py:línea`
- **Evidencia:** petición/respuesta o fragmento mínimo.
- **Impacto:** qué consigue el atacante y con qué rol.
- **Remediación:** cambio concreto aplicado o propuesto.
- **Prueba:** `tests/test_x.py::test_y`
- **Estado:** corregido / abierto / aceptado (con mitigación).

## Riesgos residuales

- Lista corta con dueño y condición de aceptación.

## Verificación

- Comandos ejecutados y resultado (pruebas, lint, CI).
```
