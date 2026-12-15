"""Fabrica de la aplicacion FastAPI de la plataforma antifraude.

Expone la API versionada bajo `/api`, conserva los endpoints heredados en la
raiz y sirve la interfaz web. El contenedor de dependencias se construye una
sola vez y se guarda en `app.state.container`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import __version__
from ..container import Container
from ..domain.errors import PlatformError
from ..settings import Settings, load_settings
from .csrf import SameOriginMiddleware
from .observability import RequestContextMiddleware
from .routers import (
    ai,
    alerts,
    analysis,
    analytics,
    audit,
    auth,
    cases,
    dashboard,
    legacy,
    predict,
    reports,
    spelling,
    system,
    users,
    watchlist,
    webhooks,
)
from .schemas import SaludResponse
from .security_headers import SecurityHeadersMiddleware

STATIC_DIR = Path(__file__).parent.parent / "web"

_TAGS = [
    {"name": "Autenticación", "description": "Sesion, contrasena y usuario actual."},
    {"name": "Análisis", "description": "Ingesta de imagenes y creacion de casos."},
    {"name": "Casos", "description": "Ciclo de vida, evidencia y observaciones."},
    {"name": "Tablero", "description": "Indicadores y series ejecutivas."},
    {
        "name": "Inteligencia",
        "description": "Analitica avanzada, riesgo, modelo y reportes ejecutivos.",
    },
    {"name": "Auditoría", "description": "Historial inmutable de acciones."},
    {"name": "Reportes", "description": "Generacion y envio del paquete de evidencia."},
    {"name": "Usuarios", "description": "Administracion de roles y accesos."},
    {"name": "Sistema", "description": "Salud y capacidades del despliegue."},
    {"name": "IA", "description": "Capacidades de IA opcionales, sin autoridad de decisión."},
    {"name": "API v1", "description": "Contrato delgado versionado (prediccion y salud)."},
    {"name": "Compatibilidad", "description": "Endpoints heredados del piloto."},
]


def create_app(
    settings: Settings | None = None,
    *,
    container: Container | None = None,
) -> FastAPI:
    """Construye la aplicacion y su grafo de dependencias."""
    resolved = container or Container.build(settings or load_settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved.startup()
        app.state.container = resolved
        resolved.analysis.warm_up()
        try:
            yield
        finally:
            pass

    app = FastAPI(
        title="Antifraude - Analisis de imagenes",
        description=(
            "Plataforma de scoring auditable de imagenes para antifraude. "
            "El modelo prioriza casos; la decision final es humana."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if resolved.settings.docs_enabled else None,
        redoc_url="/api/redoc" if resolved.settings.docs_enabled else None,
        openapi_url="/api/openapi.json" if resolved.settings.docs_enabled else None,
        openapi_tags=_TAGS,
        contact={"name": "Equipo antifraude"},
        license_info={"name": "MIT"},
    )
    app.state.container = resolved

    if resolved.settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(resolved.settings.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    if resolved.settings.trusted_hosts:
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=list(resolved.settings.trusted_hosts),
        )

    _register_errors(app)
    _register_routes(app)
    _register_openapi(app, resolved.settings)
    app.add_middleware(SecurityHeadersMiddleware, hsts=resolved.settings.cookie_secure)
    app.add_middleware(
        SameOriginMiddleware,
        cookie_name=resolved.settings.cookie_name,
    )
    app.add_middleware(RequestContextMiddleware)
    return app


def _register_openapi(app: FastAPI, settings: Settings) -> None:
    """Documenta la cookie de sesion ademas del Bearer opcional."""

    def openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            tags=app.openapi_tags,
        )
        schemes = schema.setdefault("components", {}).setdefault("securitySchemes", {})
        schemes["cookieAuth"] = {
            "type": "apiKey",
            "in": "cookie",
            "name": settings.cookie_name,
            "description": (
                "Sesion HttpOnly emitida por /api/auth/login. Es el mecanismo "
                "principal de la interfaz web."
            ),
        }
        app.openapi_schema = schema
        return schema

    app.openapi = openapi  # type: ignore[method-assign]


def _register_routes(app: FastAPI) -> None:
    app.include_router(system.router, prefix="/api")
    app.include_router(ai.router, prefix="/api")
    app.include_router(alerts.router, prefix="/api")
    app.include_router(predict.router)
    app.include_router(auth.router, prefix="/api")
    app.include_router(analysis.router, prefix="/api")
    app.include_router(cases.router, prefix="/api")
    app.include_router(dashboard.router, prefix="/api")
    app.include_router(analytics.router, prefix="/api")
    app.include_router(audit.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    app.include_router(users.router, prefix="/api")
    app.include_router(watchlist.router, prefix="/api")
    app.include_router(webhooks.router, prefix="/api")
    app.include_router(spelling.router, prefix="/api")
    # Compatibilidad: mismos paths y forma de respuesta que el piloto.
    app.include_router(legacy.router)

    @app.get(
        "/health",
        summary="Estado del servicio (compatibilidad)",
        tags=["Compatibilidad"],
        response_model=SaludResponse,
        response_model_exclude_none=True,
    )
    def health() -> SaludResponse:
        return SaludResponse(status="ok", version=__version__)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _register_errors(app: FastAPI) -> None:
    @app.exception_handler(PlatformError)
    async def platform_error(_: Request, exc: PlatformError) -> JSONResponse:
        content: dict = {"error": exc.message, "code": exc.code}
        if exc.details:
            content["details"] = exc.details
        return JSONResponse(
            status_code=exc.status_code,
            content=content,
            headers=_auth_header(exc),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "datos invalidos en la solicitud",
                "code": 2,
                "details": jsonable_encoder(exc.errors()),
            },
        )


def _auth_header(exc: PlatformError) -> dict[str, str] | None:
    if exc.status_code == 401:
        return {"WWW-Authenticate": "Bearer"}
    return None
