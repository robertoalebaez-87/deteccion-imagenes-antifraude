"""Generacion y envio del paquete de reporte de un caso."""

from __future__ import annotations

import base64
from typing import Any

from ..domain.enums import AuditAction
from ..domain.errors import DeliveryError
from ..domain.models import Case, User
from ..infrastructure.mailer import Attachment, SmtpMailer, attachment_from_bytes
from ..infrastructure.storage import CaseStorage
from ..report import build_report_pdf
from ..settings import Settings
from .audit_service import AuditService
from .case_service import CaseService

_IMAGE_SUBTYPES = {
    "jpeg": ("image", "jpeg", "jpg"),
    "jpg": ("image", "jpeg", "jpg"),
    "png": ("image", "png", "png"),
    "webp": ("image", "webp", "webp"),
}


class ReportService:
    """Construye el PDF y lo entrega por correo con trazabilidad."""

    def __init__(
        self,
        *,
        cases: CaseService,
        storage: CaseStorage,
        audit: AuditService,
        mailer: SmtpMailer,
        settings: Settings,
    ) -> None:
        self._cases = cases
        self._storage = storage
        self._audit = audit
        self._mailer = mailer
        self._settings = settings

    def render_pdf(
        self, case: Case, actor: User, *, record_audit: bool = True
    ) -> tuple[bytes, str]:
        """Genera el PDF; opcionalmente registra la accion en auditoria."""
        original = self._storage.read(case.original_path)
        heatmap = self._storage.read(case.heatmap_path)
        heatmap_url = _data_url(heatmap) if heatmap else None
        record = {
            **case.as_detail(),
            "case_id": case.id,
            "label": case.result.value,
            "priority": case.risk_level.value,
        }
        pdf_bytes = build_report_pdf(
            record,
            original,
            heatmap_url,
            [note.as_dict() for note in self._cases.notes(case.id)],
            metadata=case.metadata,
            detections=case.detections,
            explanation=case.explanation,
            history=[event.as_dict() for event in self._audit.for_case(case.id)],
            related=self._cases.similar_cases(case.id),
            logo_text="ANTIFRAUDE",
            generated_by=f"{actor.full_name} <{actor.email}>",
        )
        if record_audit:
            self._audit.record(
                AuditAction.REPORT_GENERATED,
                actor=actor,
                case_id=case.id,
                result="ok",
                description=f"Reporte PDF generado para {case.id}",
                detail={"bytes": len(pdf_bytes)},
            )
        return pdf_bytes, f"{case.id}.pdf"

    def send_report(
        self,
        case: Case,
        *,
        actor: User,
        recipients: list[str],
        message: str = "",
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        """Envia PDF, imagen original y heatmap; audita solo si el SMTP acepta."""
        pdf_bytes, _ = self.render_pdf(case, actor, record_audit=False)
        attachments: list[Attachment] = [
            attachment_from_bytes(
                f"{case.id}.pdf",
                pdf_bytes,
                maintype="application",
                subtype="pdf",
            )
        ]
        original = self._storage.read(case.original_path)
        subtype = _IMAGE_SUBTYPES.get(case.image_format.lower())
        if original and subtype:
            maintype, sub, extension = subtype
            attachments.append(
                attachment_from_bytes(
                    f"{case.id}-original.{extension}",
                    original,
                    maintype=maintype,
                    subtype=sub,
                )
            )
        heatmap = self._storage.read(case.heatmap_path)
        if heatmap:
            attachments.append(
                attachment_from_bytes(
                    f"{case.id}-heatmap.png", heatmap, maintype="image", subtype="png"
                )
            )
        if not self._mailer.configured:
            raise DeliveryError(
                "el envio de correo no esta configurado en el servidor; "
                "descarga el PDF o configura SMTP"
            )
        result = self._mailer.send(
            recipients=recipients,
            subject=f"Reporte antifraude {case.id} - riesgo {case.risk_level.label.lower()}",
            body=_email_body(case, message, actor),
            attachments=attachments,
            reply_to=actor.email,
        )
        self._audit.record(
            AuditAction.REPORT_SENT,
            actor=actor,
            case_id=case.id,
            result="enviado",
            description=f"Reporte enviado a {', '.join(result.recipients)}",
            detail={
                "recipients": list(result.recipients),
                "message_id": result.message_id,
                "attachments": [item.filename for item in attachments],
                "message": message,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {
            "case_id": case.id,
            "recipients": list(result.recipients),
            "message_id": result.message_id,
            "attachments": [item.filename for item in attachments],
            "sent_at": case.updated_at.isoformat(),
        }

    def capabilities(self) -> dict[str, Any]:
        """Estado de la entrega por correo para la interfaz."""
        return {
            "email_configured": self._mailer.configured,
            "smtp_from": self._settings.smtp_from if self._mailer.configured else None,
        }


def _data_url(payload: bytes) -> str:
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _email_body(case: Case, message: str, actor: User) -> str:
    lines = [
        "Reporte de analisis antifraude",
        "",
        f"Caso: {case.id}",
        f"Fecha: {case.created_at.isoformat()}",
        f"Resultado del modelo: {case.result.label}",
        f"Score de sintesis: {case.score:.4f} (umbral {case.threshold:.2f})",
        f"Riesgo: {case.risk_level.label}",
        f"Estado: {case.status.label}",
        f"Modelo: {case.model_version}",
        f"Hash SHA-256: {case.image_hash}",
        "",
        "Se adjuntan el reporte PDF, la imagen original y el mapa de calor.",
        "",
        "El sistema prioriza casos para revision humana: no determina fraude.",
    ]
    if message.strip():
        lines.extend(["", "Mensaje del analista:", message.strip()])
    lines.extend(["", f"Enviado por: {actor.full_name} <{actor.email}>"])
    return "\n".join(lines)
