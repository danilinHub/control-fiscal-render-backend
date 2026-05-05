from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    hash_password,
    is_admin_role,
    normalize_role,
    role_permissions,
    role_label,
    verify_password,
)
from app.models import Usuario
from app.schemas.auth import (
    AuthUserCreateRequest,
    AuthUserResponse,
    AuthUserUpdateRequest,
    SelfProfileUpdateRequest,
)
from app.services.audit_log import AuditLogService


audit_log_service = AuditLogService()
settings = get_settings()


class AuthSecurityError(ValueError):
    def __init__(self, message: str, *, status_code: int = status.HTTP_400_BAD_REQUEST) -> None:
        super().__init__(message)
        self.status_code = status_code


class AuthService:
    def authenticate(self, db: Session, *, email: str, password: str) -> Usuario:
        normalized_email = (email or "").strip().lower()
        if not normalized_email or not password:
            raise AuthSecurityError(
                "Debes indicar correo y contraseña.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user = db.scalar(select(Usuario).where(Usuario.email == normalized_email))
        if user is None:
            raise AuthSecurityError(
                "Correo o contraseña inválidos.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.activo:
            raise AuthSecurityError(
                "Tu cuenta está inactiva. Contacta a un administrador.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        self._release_expired_lock(user)
        if self._is_locked(user):
            db.commit()
            raise AuthSecurityError(
                self._locked_message(user),
                status_code=status.HTTP_423_LOCKED,
            )

        if not verify_password(password, user.password_hash):
            remaining_attempts, is_locked = self._register_failed_login(db, user)
            if is_locked:
                raise AuthSecurityError(
                    self._locked_message(user),
                    status_code=status.HTTP_423_LOCKED,
                )
            raise AuthSecurityError(
                (
                    "Correo o contraseña inválidos. "
                    f"Te quedan {remaining_attempts} intento(s) antes del bloqueo temporal."
                ),
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        return user

    def get_active_user(self, db: Session, user_id: int) -> Usuario | None:
        user = db.get(Usuario, user_id)
        if user is None or not user.activo:
            return None
        return user

    def list_active_users(self, db: Session) -> list[AuthUserResponse]:
        users = db.scalars(
            select(Usuario).where(Usuario.activo.is_(True)).order_by(Usuario.nombre.asc())
        ).all()
        return [self.to_response(user) for user in users]

    def list_users(self, db: Session) -> list[AuthUserResponse]:
        users = db.scalars(
            select(Usuario).order_by(Usuario.activo.desc(), Usuario.nombre.asc())
        ).all()
        return [self.to_response(user) for user in users]

    def create_user(
        self,
        db: Session,
        payload: AuthUserCreateRequest,
        *,
        actor_user_id: int | None = None,
    ) -> Usuario:
        normalized_email = self._normalize_email(payload.email)
        if db.scalar(select(Usuario.id).where(Usuario.email == normalized_email)) is not None:
            raise ValueError("Ya existe un usuario con ese correo.")

        user = Usuario(
            nombre=payload.nombre.strip(),
            email=normalized_email,
            rol=normalize_role(payload.rol),
            activo=bool(payload.activo),
            password_hash=hash_password(payload.password),
            failed_login_attempts=0,
            locked_until=None,
            last_failed_login_at=None,
            last_login_at=None,
        )
        db.add(user)
        try:
            db.flush()
            audit_log_service.log_event(
                db,
                table_name="usuarios",
                record_id=int(user.id),
                action="evento.creacion",
                summary=f"Usuario creado: {user.nombre} ({user.email}).",
                actor_user_id=actor_user_id,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("No fue posible crear el usuario.") from exc
        db.refresh(user)
        return user

    def update_user(
        self,
        db: Session,
        *,
        user_id: int,
        payload: AuthUserUpdateRequest,
        actor_user_id: int | None,
    ) -> Usuario | None:
        user = db.get(Usuario, user_id)
        if user is None:
            return None

        normalized_email = self._normalize_email(payload.email)
        existing = db.scalar(
            select(Usuario).where(Usuario.email == normalized_email, Usuario.id != user_id)
        )
        if existing is not None:
            raise ValueError("Ya existe otro usuario con ese correo.")

        next_role = normalize_role(payload.rol)
        if actor_user_id == user_id and not payload.activo:
            raise ValueError("No puedes desactivar tu propia cuenta.")
        if actor_user_id == user_id and next_role != "ADMIN":
            raise ValueError("No puedes quitarte el rol administrador desde tu propia sesión.")

        user.nombre = payload.nombre.strip()
        user.email = normalized_email
        user.rol = next_role
        user.activo = bool(payload.activo)

        try:
            audit_log_service.log_event(
                db,
                table_name="usuarios",
                record_id=int(user.id),
                action="evento.actualizacion",
                summary=f"Usuario actualizado: {user.nombre} ({user.email}).",
                actor_user_id=actor_user_id,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("No fue posible actualizar el usuario.") from exc
        db.refresh(user)
        return user

    def update_password(
        self,
        db: Session,
        *,
        user_id: int,
        password: str,
        actor_user_id: int | None,
    ) -> Usuario | None:
        user = db.get(Usuario, user_id)
        if user is None:
            return None

        user.password_hash = hash_password(password)
        self._reset_login_security(user)
        audit_log_service.log_event(
            db,
            table_name="usuarios",
            record_id=int(user.id),
            action="evento.password_admin",
            summary=f"Contraseña actualizada y acceso desbloqueado por administrador para {user.email}.",
            actor_user_id=actor_user_id,
        )
        db.commit()
        db.refresh(user)
        return user

    def update_self_profile(
        self,
        db: Session,
        *,
        user_id: int,
        payload: SelfProfileUpdateRequest,
    ) -> Usuario | None:
        user = db.get(Usuario, user_id)
        if user is None:
            return None

        normalized_email = self._normalize_email(payload.email)
        existing = db.scalar(
            select(Usuario).where(Usuario.email == normalized_email, Usuario.id != user_id)
        )
        if existing is not None:
            raise ValueError("Ya existe otro usuario con ese correo.")

        user.nombre = payload.nombre.strip()
        user.email = normalized_email

        try:
            audit_log_service.log_event(
                db,
                table_name="usuarios",
                record_id=int(user.id),
                action="evento.perfil_actualizado",
                summary=f"Perfil propio actualizado por {user.email}.",
                actor_user_id=int(user.id),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("No fue posible actualizar tu perfil.") from exc
        db.refresh(user)
        return user

    def update_self_password(
        self,
        db: Session,
        *,
        user_id: int,
        current_password: str,
        new_password: str,
    ) -> Usuario | None:
        user = db.get(Usuario, user_id)
        if user is None:
            return None

        if not verify_password(current_password, user.password_hash):
            raise ValueError("La contraseña actual no es correcta.")

        if current_password == new_password:
            raise ValueError("La nueva contraseña debe ser diferente a la actual.")

        user.password_hash = hash_password(new_password)
        self._reset_login_security(user)
        audit_log_service.log_event(
            db,
            table_name="usuarios",
            record_id=int(user.id),
            action="evento.password_propia",
            summary=f"Contraseña propia actualizada por {user.email}.",
            actor_user_id=int(user.id),
        )
        db.commit()
        db.refresh(user)
        return user

    def record_login(self, db: Session, *, user_id: int) -> None:
        user = db.get(Usuario, user_id)
        if user is None:
            return
        self._reset_login_security(user)
        user.last_login_at = self._now()
        audit_log_service.log_event(
            db,
            table_name="sesiones",
            record_id=int(user.id),
            action="evento.inicio_sesion",
            summary=f"Inicio de sesión exitoso para {user.email}.",
            actor_user_id=int(user.id),
        )
        db.commit()

    def record_logout(self, db: Session, *, user_id: int) -> None:
        user = db.get(Usuario, user_id)
        if user is None:
            return
        audit_log_service.log_event(
            db,
            table_name="sesiones",
            record_id=int(user.id),
            action="evento.cierre_sesion",
            summary=f"Sesión cerrada por {user.email}.",
            actor_user_id=int(user.id),
        )
        db.commit()

    def unlock_user(
        self,
        db: Session,
        *,
        user_id: int,
        actor_user_id: int | None,
    ) -> Usuario | None:
        user = db.get(Usuario, user_id)
        if user is None:
            return None

        previous_value = self._security_snapshot(user)
        self._reset_login_security(user)
        audit_log_service.log_event(
            db,
            table_name="usuarios",
            record_id=int(user.id),
            action="evento.desbloqueo_login",
            summary=f"Cuenta desbloqueada manualmente para {user.email}.",
            actor_user_id=actor_user_id,
            previous_value=previous_value,
        )
        db.commit()
        db.refresh(user)
        return user

    def to_response(self, user: Usuario) -> AuthUserResponse:
        locked_until = user.locked_until if self._is_locked(user) else None
        return AuthUserResponse(
            id=int(user.id),
            nombre=user.nombre,
            email=user.email,
            rol=user.rol,
            rol_codigo=normalize_role(user.rol),
            rol_nombre=role_label(user.rol),
            is_admin=is_admin_role(user.rol),
            permissions=sorted(role_permissions(user.rol)),
            activo=bool(user.activo),
            failed_login_attempts=int(user.failed_login_attempts or 0),
            locked_until=locked_until,
            last_failed_login_at=user.last_failed_login_at,
            last_login_at=user.last_login_at,
            is_locked=bool(locked_until),
            created_at=user.created_at,
        )

    @staticmethod
    def _normalize_email(email: str) -> str:
        normalized = (email or "").strip().lower()
        if "@" not in normalized or "." not in normalized.split("@")[-1]:
            raise ValueError("Debes indicar un correo válido.")
        return normalized

    @staticmethod
    def _now() -> datetime:
        return datetime.now()

    def _is_locked(self, user: Usuario) -> bool:
        return bool(user.locked_until and user.locked_until > self._now())

    def _release_expired_lock(self, user: Usuario) -> None:
        if user.locked_until and user.locked_until <= self._now():
            self._reset_login_security(user)

    def _reset_login_security(self, user: Usuario) -> None:
        user.failed_login_attempts = 0
        user.locked_until = None

    def _register_failed_login(self, db: Session, user: Usuario) -> tuple[int, bool]:
        previous_value = self._security_snapshot(user)
        attempts = int(user.failed_login_attempts or 0) + 1
        user.failed_login_attempts = attempts
        user.last_failed_login_at = self._now()

        is_locked = attempts >= int(settings.auth_max_failed_attempts)
        if is_locked:
            user.locked_until = self._now() + timedelta(minutes=int(settings.auth_lock_minutes))
            summary = (
                f"Cuenta bloqueada temporalmente por intentos fallidos para {user.email}. "
                f"Bloqueo hasta {user.locked_until:%Y-%m-%d %H:%M:%S}."
            )
            action = "evento.login_bloqueado"
        else:
            remaining_attempts = max(int(settings.auth_max_failed_attempts) - attempts, 0)
            summary = (
                f"Intento fallido de inicio de sesión para {user.email}. "
                f"Intentos fallidos: {attempts}. Restantes antes de bloqueo: {remaining_attempts}."
            )
            action = "evento.login_fallido"

        audit_log_service.log_event(
            db,
            table_name="sesiones",
            record_id=int(user.id),
            action=action,
            summary=summary,
            actor_user_id=int(user.id),
            previous_value=previous_value,
        )
        db.commit()
        db.refresh(user)
        remaining_attempts = max(int(settings.auth_max_failed_attempts) - int(user.failed_login_attempts or 0), 0)
        return remaining_attempts, is_locked

    def _locked_message(self, user: Usuario) -> str:
        if not user.locked_until:
            return "Tu cuenta está bloqueada temporalmente. Contacta a un administrador."
        formatted = user.locked_until.strftime("%d/%m/%Y %H:%M")
        return (
            "Tu cuenta está bloqueada temporalmente por varios intentos fallidos. "
            f"Intenta de nuevo después de {formatted} o pide desbloqueo a un administrador."
        )

    @staticmethod
    def _security_snapshot(user: Usuario) -> str:
        locked_until = user.locked_until.strftime("%Y-%m-%d %H:%M:%S") if user.locked_until else "None"
        return f"intentos={int(user.failed_login_attempts or 0)}, bloqueado_hasta={locked_until}"
