"""Envio de reportes por SMTP con adjuntos."""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from ..domain.errors import DeliveryError
from ..settings import Settings


@dataclass(frozen=True, slots=True)
class Attachment:
    """Archivo adjunto de un correo."""

    filename: str
    content: bytes
    maintype: str
    subtype: str


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    """Resultado de una entrega aceptada por el servidor SMTP."""

    message_id: str
    recipients: tuple[str, ...]


class SmtpMailer:
    """Cliente SMTP minimo para enviar el paquete de evidencia."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def configured(self) -> bool:
        return self._settings.smtp_configured

    def send(
        self,
        *,
        recipients: list[str],
        subject: str,
        body: str,
        attachments: list[Attachment],
        reply_to: str | None = None,
    ) -> DeliveryResult:
        """Compone y entrega el correo; falla con un mensaje claro si no hay SMTP."""
        settings = self._settings
        if not settings.smtp_configured:
            raise DeliveryError(
                "el envio de correo no esta configurado: define DETECCION_SMTP_HOST "
                "y DETECCION_SMTP_FROM"
            )
        clean = _validate_recipients(recipients)
        message = EmailMessage()
        message["Subject"] = _header_safe(subject)
        message["From"] = formataddr(("Antifraude", settings.smtp_from))
        message["To"] = ", ".join(clean)
        message["Message-ID"] = make_msgid(domain="antifraude.local")
        if reply_to:
            message["Reply-To"] = _header_safe(reply_to)
        message.set_content(body)
        for item in attachments:
            message.add_attachment(
                item.content,
                maintype=item.maintype,
                subtype=item.subtype,
                filename=item.filename,
            )
        try:
            context = ssl.create_default_context()
            if settings.smtp_ssl:
                with smtplib.SMTP_SSL(
                    settings.smtp_host, settings.smtp_port, timeout=20, context=context
                ) as server:
                    self._login(server)
                    server.send_message(message)
            else:
                with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
                    server.ehlo()
                    if settings.smtp_starttls:
                        server.starttls(context=context)
                        server.ehlo()
                    self._login(server)
                    server.send_message(message)
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            raise DeliveryError(f"el servidor SMTP rechazo el envio: {exc}") from exc
        return DeliveryResult(message_id=str(message["Message-ID"]), recipients=tuple(clean))

    def _login(self, server: smtplib.SMTP) -> None:
        if self._settings.smtp_username:
            server.login(self._settings.smtp_username, self._settings.smtp_password)


def attachment_from_bytes(
    filename: str, content: bytes, *, subtype: str = "octet-stream", maintype: str = "application"
) -> Attachment:
    """Construye un adjunto tipado."""
    return Attachment(
        filename=_safe_filename(filename),
        content=content,
        maintype=maintype,
        subtype=subtype,
    )


def _validate_recipients(recipients: list[str]) -> list[str]:
    if not recipients:
        raise DeliveryError("debes indicar al menos un destinatario")
    if len(recipients) > 10:
        raise DeliveryError("maximo 10 destinatarios por envio")
    clean: list[str] = []
    for recipient in recipients:
        value = recipient.strip()
        if "\n" in value or "\r" in value or "@" not in value or "." not in value.split("@")[-1]:
            raise DeliveryError(f"direccion de correo invalida: {recipient}")
        if len(value) > 254:
            raise DeliveryError("direccion de correo demasiado larga")
        if value.lower() not in (item.lower() for item in clean):
            clean.append(value)
    return clean


def _header_safe(value: str) -> str:
    return value.replace("\r", " ").replace("\n", " ").strip()


def _safe_filename(value: str) -> str:
    name = Path(value).name
    cleaned = "".join(char for char in name if char.isalnum() or char in ".-_")
    return cleaned or "adjunto.bin"
