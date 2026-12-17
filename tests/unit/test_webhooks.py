"""Webhooks: encolado desde auditoria, firma y reintentos."""

from __future__ import annotations

import hashlib
import hmac
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from deteccion_imagenes_antifraude.db.database import Database
from deteccion_imagenes_antifraude.domain.enums import AuditAction, Role
from deteccion_imagenes_antifraude.domain.errors import ValidationError
from deteccion_imagenes_antifraude.domain.models import User
from deteccion_imagenes_antifraude.repositories.audit_repository import AuditRepository
from deteccion_imagenes_antifraude.repositories.webhook_repository import WebhookRepository
from deteccion_imagenes_antifraude.services.audit_service import AuditService
from deteccion_imagenes_antifraude.services.webhook_service import WebhookService, _post_json

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SECRET = "secreto-de-prueba-1234567890"


class _Sender:
    """Doble que registra llamadas y devuelve estados predefinidos."""

    def __init__(self, *statuses: int) -> None:
        self.statuses = list(statuses)
        self.calls: list[tuple[str, bytes, dict[str, str]]] = []

    def __call__(self, url: str, body: bytes, headers: dict[str, str]) -> int:
        self.calls.append((url, body, headers))
        return self.statuses.pop(0) if self.statuses else 200


def _services(tmp_path: Path, sender: _Sender):
    database = Database(tmp_path / "webhooks.db")
    database.migrate()
    audit = AuditService(AuditRepository(database))
    service = WebhookService(WebhookRepository(database), audit, sender=sender)
    return database, audit, service


def _user() -> User:
    return User(
        id="u-admin",
        email="admin@example.com",
        full_name="Administrador",
        role=Role.ADMIN,
        is_active=True,
        created_at=NOW,
    )


def _webhook(service: WebhookService, events: list[str] | None = None):
    return service.create(
        url="https://siem.example/hook",
        secret=SECRET,
        description="SIEM",
        events=events or ["case.created"],
        actor=_user(),
    )


def test_encola_desde_auditoria_y_firma_la_entrega(tmp_path: Path) -> None:
    # Arrange
    sender = _Sender(200)
    _, audit, service = _services(tmp_path, sender)
    _webhook(service)
    audit.record(
        AuditAction.CASE_CREATED,
        actor=_user(),
        case_id="C-20260101-AAAAAA-0001",
        result="ok",
        description="Caso creado",
        detail={"score": 0.9},
    )

    # Act
    result = service.run_once(now=NOW)

    # Assert
    assert result == {"delivered": 1, "retried": 0, "failed": 0, "enqueued": 1}
    url, body, headers = sender.calls[0]
    expected = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    assert url == "https://siem.example/hook"
    assert headers["X-Antifraude-Event"] == "case.created"
    assert headers["X-Antifraude-Signature"] == expected
    assert service.run_once(now=NOW)["enqueued"] == 0


def test_reintenta_con_backoff_hasta_entregar(tmp_path: Path) -> None:
    # Arrange
    sender = _Sender(500, 200)
    _, audit, service = _services(tmp_path, sender)
    _webhook(service)
    audit.record(
        AuditAction.CASE_CREATED,
        actor=_user(),
        result="ok",
        description="Caso creado",
    )

    # Act
    first = service.run_once(now=NOW)
    second = service.run_once(now=NOW + timedelta(seconds=31))

    # Assert
    assert first["delivered"] == 0
    assert first["retried"] == 1
    assert second["delivered"] == 1
    assert second["enqueued"] == 0


def test_valida_url_secreto_y_eventos(tmp_path: Path) -> None:
    # Arrange
    _, _, service = _services(tmp_path, _Sender())

    # Act / Assert
    with pytest.raises(ValidationError, match="http"):
        service.create(url="ftp://siem", secret=SECRET, description="", events=[], actor=_user())
    with pytest.raises(ValidationError, match="secreto"):
        service.create(
            url="https://siem.example",
            secret="corto",
            description="",
            events=[],
            actor=_user(),
        )
    with pytest.raises(ValidationError, match="evento"):
        service.create(
            url="https://siem.example",
            secret=SECRET,
            description="",
            events=["evento.inventado"],
            actor=_user(),
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/hook",
        "http://localhost/hook",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/hook",
        "http://10.0.0.5/hook",
    ],
)
def test_rechaza_url_interna_al_crear(tmp_path: Path, url: str) -> None:
    # Arrange
    _, _, service = _services(tmp_path, _Sender())

    # Act / Assert
    with pytest.raises(ValidationError, match=r"privada|local"):
        service.create(url=url, secret=SECRET, description="", events=[], actor=_user())


def test_entrega_rechaza_un_dns_privado(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: el dominio resuelve a una IP de red interna.
    def fake_getaddrinfo(*args: object, **kwargs: object) -> list[tuple]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    # Act / Assert
    with pytest.raises(ValidationError, match="privada"):
        _post_json("https://interno.example/hook", b"{}", {})
