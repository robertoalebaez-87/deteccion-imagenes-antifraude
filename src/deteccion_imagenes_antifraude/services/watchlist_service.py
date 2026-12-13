"""Listas de vigilancia: validacion, coincidencia y gestion auditada."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..domain.clock import utc_now
from ..domain.enums import AuditAction
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..domain.models import User
from ..perceptual import hamming_distance
from ..repositories.watchlist_repository import (
    WatchlistEntry,
    WatchlistHit,
    WatchlistRepository,
)
from .audit_service import AuditService

ENTRY_TYPES = frozenset({"hash", "phash", "domain", "email"})
PHASH_MAX_DISTANCE = 6
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_HEX_16 = re.compile(r"^[0-9a-f]{16}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


@dataclass(frozen=True, slots=True)
class WatchlistMatch:
    """Coincidencia detectada durante un analisis."""

    entry_id: int
    entry_type: str
    value: str
    label: str
    matched_value: str


class WatchlistService:
    """Reglas de las listas y consulta rapida en la ingesta."""

    def __init__(self, repository: WatchlistRepository, audit: AuditService) -> None:
        self._repository = repository
        self._audit = audit

    # ------------------------------------------------------------- consulta
    def list_entries(self) -> list[WatchlistEntry]:
        return self._repository.list_entries()

    def hits_for_case(self, case_id: str) -> list[WatchlistHit]:
        return self._repository.hits_for_case(case_id)

    def check(
        self,
        *,
        image_hash: str,
        perceptual_hash: str | None,
        source_url: str | None,
        emails: Iterable[str] = (),
    ) -> list[WatchlistMatch]:
        """Compara la evidencia con las entradas activas."""
        entries = self._repository.list_entries(active_only=True)
        if not entries:
            return []
        host = _hostname(source_url)
        known_emails = {email.strip().lower() for email in emails if email}
        hash_value = (image_hash or "").strip().lower()
        phash_value = (perceptual_hash or "").strip().lower()
        matches: list[WatchlistMatch] = []
        for entry in entries:
            matched = _match_entry(
                entry,
                image_hash=hash_value,
                perceptual_hash=phash_value,
                host=host,
                emails=known_emails,
            )
            if matched is None:
                continue
            matches.append(
                WatchlistMatch(
                    entry_id=entry.id,
                    entry_type=entry.entry_type,
                    value=entry.value,
                    label=entry.label,
                    matched_value=matched,
                )
            )
        return matches

    def record_hits(self, case_id: str, matches: Iterable[WatchlistMatch]) -> int:
        """Guarda las coincidencias del caso; devuelve cuantas eran nuevas."""
        now = utc_now()
        return sum(
            1
            for match in matches
            if self._repository.record_hit(
                entry_id=match.entry_id,
                case_id=case_id,
                matched_value=match.matched_value,
                now=now,
            )
        )

    # ------------------------------------------------------------ gestion
    def create(
        self,
        *,
        entry_type: str,
        value: str,
        label: str,
        actor: User,
    ) -> WatchlistEntry:
        kind, normalized = _normalize(entry_type, value)
        if self._repository.find(kind, normalized) is not None:
            raise ConflictError("ya existe una entrada con ese tipo y valor")
        now = utc_now()
        entry = self._repository.create(
            entry_type=kind,
            value=normalized,
            label=_label(label),
            created_by=actor.email,
            now=now,
        )
        self._audit.record(
            AuditAction.WATCHLIST_CREATED,
            actor=actor,
            result="ok",
            description=f"Entrada de vigilancia {kind}: {normalized}",
            detail={"entry": entry.as_dict()},
        )
        return entry

    def update(
        self,
        entry_id: int,
        *,
        value: str | None = None,
        label: str | None = None,
        active: bool | None = None,
        actor: User,
    ) -> WatchlistEntry:
        current = self._repository.get(entry_id)
        if current is None:
            raise NotFoundError(f"entrada de vigilancia no encontrada: {entry_id}")
        fields: dict[str, object] = {}
        if value is not None:
            kind, normalized = _normalize(current.entry_type, value)
            duplicate = self._repository.find(kind, normalized)
            if duplicate is not None and duplicate.id != current.id:
                raise ConflictError("ya existe una entrada con ese tipo y valor")
            fields["value"] = normalized
        if label is not None:
            fields["label"] = _label(label)
        if active is not None:
            fields["active"] = bool(active)
        updated = self._repository.update(entry_id, **fields)
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError(f"entrada de vigilancia no encontrada: {entry_id}")
        self._audit.record(
            AuditAction.WATCHLIST_UPDATED,
            actor=actor,
            result="ok",
            description=f"Entrada de vigilancia actualizada: {updated.value}",
            detail={"before": current.as_dict(), "after": updated.as_dict()},
        )
        return updated

    def delete(self, entry_id: int, *, actor: User) -> None:
        current = self._repository.get(entry_id)
        if current is None:
            raise NotFoundError(f"entrada de vigilancia no encontrada: {entry_id}")
        if not self._repository.delete(entry_id):
            raise NotFoundError(f"entrada de vigilancia no encontrada: {entry_id}")
        self._audit.record(
            AuditAction.WATCHLIST_DELETED,
            actor=actor,
            result="ok",
            description=f"Entrada de vigilancia eliminada: {current.value}",
            detail={"entry": current.as_dict()},
        )


def _normalize(entry_type: str, value: str) -> tuple[str, str]:
    """Valida el tipo y normaliza el valor antes de guardarlo."""
    kind = (entry_type or "").strip().lower()
    if kind not in ENTRY_TYPES:
        raise ValidationError("tipo de vigilancia invalido: usa hash, phash, domain o email")
    raw = (value or "").strip()
    if kind == "hash":
        normalized = raw.lower().removeprefix("sha256:").replace(" ", "")
        if not _HEX_64.fullmatch(normalized):
            raise ValidationError("el hash de vigilancia debe ser SHA-256 hexadecimal")
        return kind, normalized
    if kind == "phash":
        normalized = raw.lower().replace(" ", "")
        if not _HEX_16.fullmatch(normalized):
            raise ValidationError("el pHash de vigilancia debe tener 16 caracteres hex")
        return kind, normalized
    if kind == "domain":
        host = _hostname(raw)
        if not host or "." not in host:
            raise ValidationError("el dominio de vigilancia no es valido")
        return kind, host
    normalized = raw.lower()
    if not _EMAIL.fullmatch(normalized):
        raise ValidationError("el correo de vigilancia no es valido")
    return kind, normalized


def _label(value: str) -> str:
    clean = " ".join((value or "").split())
    if len(clean) > 120:
        raise ValidationError("la etiqueta no puede superar 120 caracteres")
    return clean


def _hostname(url: str | None) -> str:
    """Host normalizado de una URL o dominio."""
    if not url:
        return ""
    parsed = urlsplit(url if "://" in url else f"//{url}")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    return host.removeprefix("www.")


def _match_entry(
    entry: WatchlistEntry,
    *,
    image_hash: str,
    perceptual_hash: str,
    host: str,
    emails: set[str],
) -> str | None:
    """Valor coincidente con la entrada, o None."""
    if entry.entry_type == "hash":
        return image_hash if image_hash and image_hash == entry.value else None
    if entry.entry_type == "phash":
        if not perceptual_hash or not host_is_hex(perceptual_hash, entry.value):
            return None
        try:
            distance = hamming_distance(perceptual_hash, entry.value)
        except ValueError:
            return None
        return perceptual_hash if distance <= PHASH_MAX_DISTANCE else None
    if entry.entry_type == "domain":
        if not host:
            return None
        if host == entry.value or host.endswith("." + entry.value):
            return host
        return None
    if entry.entry_type == "email":
        return entry.value if entry.value in emails else None
    return None


def host_is_hex(first: str, second: str) -> bool:
    """Indica si ambos valores son hashes hex del mismo largo."""
    return (
        len(first) == len(second)
        and len(first) > 0
        and all(char in "0123456789abcdef" for char in first + second)
    )


def watchlist_signal(matches: list[WatchlistMatch]) -> dict[str, object]:
    """Senal serializable para el motor de detecciones."""
    labels = ", ".join(f"{item.entry_type}:{item.value}" for item in matches)
    return {
        "key": "watchlist",
        "label": "Coincidencia con lista de vigilancia",
        "status": "detected",
        "status_label": "Detectado",
        "alarming": True,
        "score": 1.0,
        "confidence": 1.0,
        "source": "lista-de-vigilancia",
        "detail": f"La evidencia coincide con entradas vigiladas: {labels}.",
        "evidence": [
            f"{item.entry_type}: {item.value}" + (f" ({item.label})" if item.label else "")
            for item in matches
        ],
    }
