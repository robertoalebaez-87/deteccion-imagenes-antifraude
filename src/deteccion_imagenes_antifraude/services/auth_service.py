"""Autenticacion, sesiones y gestion de usuarios."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..domain.clock import utc_now
from ..domain.enums import AuditAction, Role
from ..domain.errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ValidationError,
)
from ..domain.models import User
from ..infrastructure.security import (
    create_access_token,
    decode_access_token,
    generate_id,
    hash_password,
    validate_password_strength,
    verify_password,
)
from ..infrastructure.totp import (
    generate_recovery_codes,
    generate_secret,
    hash_recovery_code,
    provisioning_uri,
    verify_totp,
)
from ..repositories.token_repository import TokenRepository
from ..repositories.user_repository import UserRepository
from ..settings import Settings
from .audit_service import AuditService

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_MAX_ATTEMPTS = 5
_WINDOW_SECONDS = 300
_DUMMY_HASH = (
    "scrypt$16384$8$1$"
    "00112233445566778899aabbccddeeff$"
    "0000000000000000000000000000000000000000000000000000000000000000"
)


@dataclass(frozen=True, slots=True)
class Session:
    """Token emitido y datos del usuario autenticado."""

    token: str
    expires_at: datetime
    user: User


class AuthService:
    """Reglas de acceso de la plataforma."""

    def __init__(
        self,
        repository: UserRepository,
        tokens: TokenRepository,
        audit: AuditService,
        settings: Settings,
    ) -> None:
        self._repository = repository
        self._tokens = tokens
        self._audit = audit
        self._settings = settings
        self._attempts: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------- arranque
    def ensure_seed_admin(self) -> User | None:
        """Crea el administrador inicial si la base esta vacia."""
        if self._repository.count() > 0:
            return None
        email = self._settings.admin_email.strip().lower()
        if not _EMAIL_RE.match(email):
            raise ValidationError("DETECCION_ADMIN_EMAIL no es un correo valido")
        user = self._repository.create(
            user_id=generate_id(),
            email=email,
            full_name="Administrador",
            role=Role.ADMIN,
            password_hash=hash_password(self._settings.admin_password),
            must_change_password=True,
            created_at=utc_now(),
        )
        self._audit.record(
            AuditAction.USER_CREATED,
            actor_email="sistema",
            actor_name="Sistema",
            result="ok",
            description="Administrador inicial creado",
            detail={"email": email, "role": Role.ADMIN.value, "seed": True},
        )
        return user

    # ------------------------------------------------------------- sesiones
    def login(
        self,
        email: str,
        password: str,
        *,
        otp: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Session:
        """Autentica credenciales (y segundo factor) y emite un JWT."""
        normalized = email.strip().lower()
        self._check_rate_limit(normalized, ip_address)
        credentials = self._repository.credentials(normalized)
        if credentials is None:
            verify_password(password, _DUMMY_HASH)
            self._register_failure(normalized, ip_address, user_agent)
            raise AuthenticationError("correo o contrasena incorrectos")
        user, password_hash = credentials
        if not verify_password(password, password_hash):
            self._register_failure(normalized, ip_address, user_agent)
            raise AuthenticationError("correo o contrasena incorrectos")
        if not user.is_active:
            self._register_failure(normalized, ip_address, user_agent, reason="inactivo")
            raise AuthenticationError("la cuenta esta desactivada")
        if user.mfa_enabled and not self._verify_mfa(user, otp):
            self._register_failure(normalized, ip_address, user_agent, reason="mfa")
            raise AuthenticationError("codigo MFA invalido o ausente")
        self._clear_attempts(normalized, ip_address)
        at = utc_now()
        self._tokens.purge_expired(at)
        self._repository.mark_login(user.id, at)
        refreshed = self._repository.get_by_id(user.id) or user
        token, expires = create_access_token(
            user_id=refreshed.id,
            email=refreshed.email,
            role=refreshed.role.value,
            secret=self._settings.jwt_secret,
            ttl_minutes=self._settings.jwt_ttl_minutes,
            now=at,
        )
        self._audit.record(
            AuditAction.AUTH_LOGIN,
            actor=refreshed,
            result="ok",
            description=f"Inicio de sesion de {refreshed.email}",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return Session(token=token, expires_at=expires, user=refreshed)

    def authenticate(self, token: str) -> User:
        """Resuelve el usuario de un token vigente y no revocado."""
        payload = decode_access_token(token, self._settings.jwt_secret)
        jti = str(payload.get("jti") or "")
        if jti and self._tokens.is_revoked(jti):
            raise AuthenticationError("sesion revocada")
        user = self._repository.get_by_id(str(payload.get("sub", "")))
        if user is None or not user.is_active:
            raise AuthenticationError("sesion invalida o cuenta desactivada")
        return user

    def logout(
        self,
        user: User,
        *,
        token: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self._revoke(token, user)
        self._audit.record(
            AuditAction.AUTH_LOGOUT,
            actor=user,
            result="ok",
            description=f"Cierre de sesion de {user.email}",
            ip_address=ip_address,
            user_agent=user_agent,
        )

    # ---------------------------------------------------------------- MFA
    def setup_mfa(self, user: User) -> dict[str, str]:
        """Genera un secreto pendiente y la URI para el autenticador."""
        if user.mfa_enabled:
            raise ConflictError("la autenticacion en dos pasos ya esta activa")
        secret = generate_secret()
        self._repository.set_mfa_secret(user.id, secret)
        return {
            "secret": secret,
            "otpauth_url": provisioning_uri(secret, user.email),
        }

    def enable_mfa(self, user: User, code: str) -> list[str]:
        """Confirma el primer codigo y entrega los codigos de recuperacion."""
        secret = self._repository.mfa_secret(user.id)
        if not secret:
            raise ValidationError("inicia la configuracion de MFA antes de confirmar")
        if not verify_totp(secret, code):
            raise ValidationError("codigo MFA invalido")
        self._repository.set_mfa_enabled(user.id, True)
        codes = generate_recovery_codes()
        self._repository.replace_recovery_codes(
            user.id,
            [hash_recovery_code(code) for code in codes],
            utc_now(),
        )
        self._audit.record(
            AuditAction.MFA_ENABLED,
            actor=user,
            result="ok",
            description="Autenticacion en dos pasos activada",
            detail={"recovery_codes": len(codes)},
        )
        return codes

    def disable_mfa(self, user: User, password: str, code: str) -> None:
        """Exige contrasena y segundo factor para desactivar MFA."""
        credentials = self._repository.credentials(user.email)
        if credentials is None or not verify_password(password, credentials[1]):
            raise AuthenticationError("la contrasena actual no es correcta")
        if not self._verify_mfa(user, code):
            raise ValidationError("codigo MFA invalido")
        self._repository.disable_mfa(user.id)
        self._audit.record(
            AuditAction.MFA_DISABLED,
            actor=user,
            result="ok",
            description="Autenticacion en dos pasos desactivada",
        )

    def _verify_mfa(self, user: User, otp: str | None) -> bool:
        """Valida TOTP o, como respaldo, un codigo de recuperacion."""
        secret = self._repository.mfa_secret(user.id)
        if secret and verify_totp(secret, otp or ""):
            return True
        if otp:
            return self._repository.consume_recovery_code(
                user.id,
                hash_recovery_code(otp),
                utc_now(),
            )
        return False

    def _revoke(self, token: str | None, user: User) -> None:
        """Invalida el token actual antes de borrar la cookie."""
        if not token:
            return
        try:
            payload = decode_access_token(token, self._settings.jwt_secret)
            jti = str(payload.get("jti") or "")
            expires = int(payload.get("exp") or 0)
        except (AuthenticationError, TypeError, ValueError):
            return
        if not jti or not expires:
            return
        self._tokens.revoke(
            jti=jti,
            user_id=user.id,
            expires_at=datetime.fromtimestamp(expires, tz=UTC),
            revoked_at=utc_now(),
            reason="logout",
        )

    # ------------------------------------------------------------ contrasena
    def change_password(self, user: User, current: str, new: str) -> User:
        """Cambia la contrasena propia verificando la actual."""
        credentials = self._repository.credentials(user.email)
        if credentials is None or not verify_password(current, credentials[1]):
            raise AuthenticationError("la contrasena actual no es correcta")
        validate_password_strength(new)
        if verify_password(new, credentials[1]):
            raise ValidationError("la nueva contrasena debe ser distinta de la actual")
        updated = self._repository.update(
            user.id, password_hash=hash_password(new), must_change_password=False
        )
        self._audit.record(
            AuditAction.USER_PASSWORD_CHANGED,
            actor=user,
            result="ok",
            description=f"Contrasena actualizada para {user.email}",
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError("usuario no encontrado")
        return updated

    # ----------------------------------------------------------- usuarios
    def create_user(
        self,
        actor: User,
        *,
        email: str,
        full_name: str,
        role: str,
        password: str,
    ) -> User:
        if not _EMAIL_RE.match(email.strip()):
            raise ValidationError("correo electronico invalido")
        if not full_name.strip():
            raise ValidationError("el nombre es obligatorio")
        try:
            resolved_role = Role(role)
        except ValueError as exc:
            raise ValidationError(f"rol invalido: {role}") from exc
        normalized = email.strip().lower()
        if self._repository.get_by_email(normalized):
            raise ConflictError("ya existe un usuario con ese correo")
        validate_password_strength(password)
        created = self._repository.create(
            user_id=generate_id(),
            email=normalized,
            full_name=full_name.strip(),
            role=resolved_role,
            password_hash=hash_password(password),
            must_change_password=True,
            created_at=utc_now(),
        )
        self._audit.record(
            AuditAction.USER_CREATED,
            actor=actor,
            result="ok",
            description=f"Usuario creado: {created.email}",
            detail={"email": created.email, "role": created.role.value},
        )
        return created

    def update_user(
        self,
        actor: User,
        target_id: str,
        *,
        full_name: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        password: str | None = None,
    ) -> User:
        target = self._repository.get_by_id(target_id)
        if target is None:
            raise NotFoundError("usuario no encontrado")
        if target.id == actor.id and (role is not None or is_active is False):
            raise PermissionDeniedError("no puedes cambiar tu propio rol ni desactivarte")
        resolved_role: Role | None = None
        if role is not None:
            try:
                resolved_role = Role(role)
            except ValueError as exc:
                raise ValidationError(f"rol invalido: {role}") from exc
        if (
            target.role is Role.ADMIN
            and resolved_role is not None
            and resolved_role is not Role.ADMIN
            and not _has_other_active_admin(self._repository, target)
        ):
            raise ConflictError("debe existir al menos un administrador activo")
        if (
            is_active is False
            and target.role is Role.ADMIN
            and not _has_other_active_admin(self._repository, target)
        ):
            raise ConflictError("debe existir al menos un administrador activo")
        password_hash = None
        if password:
            validate_password_strength(password)
            password_hash = hash_password(password)
        updated = self._repository.update(
            target.id,
            full_name=full_name,
            role=resolved_role,
            is_active=is_active,
            password_hash=password_hash,
            must_change_password=True if password_hash else None,
        )
        self._audit.record(
            AuditAction.USER_UPDATED,
            actor=actor,
            result="ok",
            description=f"Usuario actualizado: {target.email}",
            detail={
                "email": target.email,
                "role": resolved_role.value if resolved_role else target.role.value,
                "is_active": is_active if is_active is not None else target.is_active,
                "password_reset": bool(password_hash),
            },
        )
        if updated is None:  # pragma: no cover - defensa
            raise NotFoundError("usuario no encontrado")
        return updated

    def list_users(self) -> list[User]:
        return self._repository.list_all()

    # ------------------------------------------------------------ limites
    def _check_rate_limit(self, email: str, ip: str | None) -> None:
        key = _attempt_key(email, ip)
        now = time.monotonic()
        with self._lock:
            attempts = self._attempts.setdefault(key, deque())
            while attempts and now - attempts[0] > _WINDOW_SECONDS:
                attempts.popleft()
            if len(attempts) >= _MAX_ATTEMPTS:
                remaining = int(_WINDOW_SECONDS - (now - attempts[0])) + 1
                raise RateLimitError(
                    f"demasiados intentos fallidos; intente de nuevo en {remaining} s"
                )

    def _register_failure(
        self,
        email: str,
        ip: str | None,
        user_agent: str | None,
        *,
        reason: str = "credenciales",
    ) -> None:
        key = _attempt_key(email, ip)
        with self._lock:
            self._attempts.setdefault(key, deque()).append(time.monotonic())
        self._audit.record(
            AuditAction.AUTH_LOGIN_FAILED,
            actor_email=email,
            actor_name="Intento de acceso",
            result="denegado",
            description=f"Intento de acceso fallido ({reason})",
            detail={"email": email},
            ip_address=ip,
            user_agent=user_agent,
        )

    def _clear_attempts(self, email: str, ip: str | None) -> None:
        with self._lock:
            self._attempts.pop(_attempt_key(email, ip), None)


def _attempt_key(email: str, ip: str | None) -> str:
    return f"{email}|{ip or 'sin-ip'}"


def _has_other_active_admin(repository: UserRepository, target: User) -> bool:
    return any(
        user.role is Role.ADMIN and user.is_active and user.id != target.id
        for user in repository.list_all()
    )


def user_permissions(user: User) -> frozenset[str]:
    """Permisos efectivos del usuario (atajo para DTOs)."""
    from ..domain.permissions import permissions_for

    return permissions_for(user.role)


def public_user(user: User) -> dict[str, Any]:
    """DTO publico de usuario con permisos."""
    return {**user.as_public_dict(), "permissions": sorted(user_permissions(user))}
