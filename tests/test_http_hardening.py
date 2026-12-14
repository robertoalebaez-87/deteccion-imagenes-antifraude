"""Pruebas de endurecimiento HTTP y contratos de capacidades.

Estas pruebas nacen de la auditoria forense de QA: la plataforma no enviaba
cabeceras de seguridad, no marcaba la API como no cacheable y la interfaz no
conocia el limite real de carga del servidor. Aqui se fija ese comportamiento.
"""

from __future__ import annotations

import io
import os
import struct
import zlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from deteccion_imagenes_antifraude.api.app import create_app
from deteccion_imagenes_antifraude.container import Container
from deteccion_imagenes_antifraude.entities import Configuration, Evaluation, EvaluationOutcome
from deteccion_imagenes_antifraude.settings import Settings

ADMIN_EMAIL = "admin@antifraude.local"
ADMIN_PASSWORD = "Antifraude2026!"
JWT_SECRET = "hardening-secret-1234567890-abcdefghijk"
MAX_UPLOAD_BYTES = 4096


def _image_bytes(size: tuple[int, int] = (64, 64)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (110, 90, 70)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _evaluator(path: Path, config: Configuration) -> EvaluationOutcome:
    from datetime import UTC, datetime

    return EvaluationOutcome(
        evaluation=Evaluation(
            image_hash="0" * 64,
            label="real",
            score=0.1,
            model_version="modelo-de-prueba",
            threshold=config.threshold,
            source="external",
            low_confidence=False,
            recommendation="standard_review",
            created_at=datetime.now(UTC),
            retention_days=365,
        ),
        audit_line=1,
    )


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    values = {
        "database_path": tmp_path / "antifraude.db",
        "storage_dir": tmp_path / "cases",
        "secret_file": tmp_path / "jwt.secret",
        "jwt_secret": JWT_SECRET,
        "admin_email": ADMIN_EMAIL,
        "admin_password": ADMIN_PASSWORD,
        "max_upload_bytes": MAX_UPLOAD_BYTES,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def _app(settings: Settings):
    container = Container.build(settings, evaluator=_evaluator)
    return create_app(container=container)


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(_app(_settings(tmp_path))) as test_client:
        yield test_client


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 200, response.text
    client.headers["x-csrf-token"] = client.cookies.get("antifraude_csrf", "")
    container = client.app.state.container
    with container.database.connect() as connection:
        connection.execute("UPDATE users SET must_change_password = 0")
        connection.commit()


# --------------------------------------------------------------- cabeceras
def test_spa_document_sets_strict_security_headers(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "geolocation=()" in response.headers["permissions-policy"]
    assert "strict-transport-security" not in response.headers


def test_api_responses_are_not_cacheable(client: TestClient) -> None:
    public = client.get("/api/health")
    assert public.status_code == 200
    assert public.headers["cache-control"] == "no-store"

    anonymous = client.get("/api/cases")
    assert anonymous.status_code == 401
    assert anonymous.headers["cache-control"] == "no-store"
    assert anonymous.headers["x-content-type-options"] == "nosniff"


def test_api_docs_keep_csp_disabled_for_cdn_assets(client: TestClient) -> None:
    response = client.get("/api/docs")

    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


def test_static_assets_keep_csp_disabled(client: TestClient) -> None:
    response = client.get("/static/styles.css")

    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


def test_hsts_is_sent_only_when_cookie_is_secure(tmp_path: Path) -> None:
    with TestClient(_app(_settings(tmp_path, cookie_secure=True))) as secure_client:
        response = secure_client.get("/")
    assert response.headers["strict-transport-security"].startswith("max-age=31536000")


# ------------------------------------------------------------- capacidades
def test_capabilities_publish_ingest_limits(client: TestClient) -> None:
    _login(client)

    body = client.get("/api/capabilities").json()

    assert body["max_upload_bytes"] == MAX_UPLOAD_BYTES
    assert body["max_batch_files"] == 20
    assert 0.0 <= body["threshold"] <= 1.0
    assert body["threshold_source"] == "config/threshold.yaml"


def test_upload_over_limit_is_rejected_with_server_message(client: TestClient) -> None:
    _login(client)
    oversized = b"x" * (MAX_UPLOAD_BYTES + 1)

    response = client.post("/api/analyze", files={"image": ("grande.jpg", oversized, "image/jpeg")})

    assert response.status_code == 422
    assert "supera el limite" in response.json()["error"]


def _png_header(width: int, height: int) -> bytes:
    """PNG minimo con dimensiones declaradas y sin datos de pixeles."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IEND", b"")
    )


def test_pixel_bomb_is_rejected_before_inference(client: TestClient) -> None:
    _login(client)
    payload = _png_header(10_000, 9_000)

    response = client.post("/api/analyze", files={"image": ("bomba.png", payload, "image/png")})

    assert response.status_code == 422
    assert "megapixeles" in response.json()["error"]


def test_settings_reject_wildcard_cors(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        _settings(tmp_path, cors_origins=("*",))

    with pytest.raises(ValueError):
        _settings(tmp_path, cors_origins=("antifraude.local",))


@pytest.mark.skipif(os.name != "posix", reason="permisos POSIX")
def test_generated_secret_is_owner_only(tmp_path: Path) -> None:
    from deteccion_imagenes_antifraude.settings import load_settings

    settings = load_settings(
        tmp_path / "config.toml",
        environ={
            "DETECCION_DATABASE_PATH": str(tmp_path / "db.sqlite"),
            "DETECCION_STORAGE_DIR": str(tmp_path / "cases"),
            "DETECCION_SECRET_FILE": str(tmp_path / "jwt.secret"),
        },
    )

    secret = Path(settings.secret_file)
    assert secret.is_file()
    assert (secret.stat().st_mode & 0o777) == 0o600


# ------------------------------------------------------------------ sesion
def test_session_cookie_is_httponly_and_samesite_lax(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
    )

    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith("antifraude_session=")
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=" in cookie


def test_login_is_rate_limited_after_five_failures(client: TestClient) -> None:
    for _ in range(5):
        failed = client.post(
            "/api/auth/login", json={"email": ADMIN_EMAIL, "password": "incorrecta123"}
        )
        assert failed.status_code == 401

    blocked = client.post(
        "/api/auth/login", json={"email": ADMIN_EMAIL, "password": "incorrecta123"}
    )
    assert blocked.status_code == 429
    assert "demasiados intentos" in blocked.json()["error"]


# ---------------------------------------------------------------- evidencia
def test_case_image_is_private_and_not_sniffable(client: TestClient) -> None:
    _login(client)
    analyzed = client.post(
        "/api/analyze",
        files={"image": ("evidencia.jpg", _image_bytes(), "image/jpeg")},
        data={"assigned_to": ADMIN_EMAIL},
    )
    assert analyzed.status_code == 200, analyzed.text
    case_id = analyzed.json()["case"]["id"]

    image = client.get(f"/api/cases/{case_id}/image")

    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/")
    assert image.headers["cache-control"].startswith("private")
    assert image.headers["x-content-type-options"] == "nosniff"


def test_hosts_permitidos_y_docs_desactivables(tmp_path: Path) -> None:
    # Arrange
    app = _app(_settings(tmp_path, trusted_hosts=("permitido.test",), docs_enabled=False))

    # Act / Assert
    with TestClient(app) as client:
        assert client.get("/api/health", headers={"host": "permitido.test"}).status_code == 200
        assert client.get("/api/health", headers={"host": "otro.test"}).status_code == 400
        docs = client.get("/api/openapi.json", headers={"host": "permitido.test"})
        assert docs.status_code == 404


def test_static_revalida_para_no_servir_codigo_viejo(client: TestClient) -> None:
    response = client.get("/static/js/api.js")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
