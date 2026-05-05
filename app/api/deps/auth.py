from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import has_any_permission, has_permission
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.services.auth import AuthService


SESSION_USER_KEY = "user_id"
auth_service = AuthService()


def get_current_user_optional(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthUserResponse | None:
    user_id = request.session.get(SESSION_USER_KEY)
    if not user_id:
        return None

    user = auth_service.get_active_user(db, int(user_id))
    if user is None:
        request.session.clear()
        return None

    return auth_service.to_response(user)


def get_current_user(
    current_user: AuthUserResponse | None = Depends(get_current_user_optional),
) -> AuthUserResponse:
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Debes iniciar sesión para continuar.",
        )
    return current_user


def require_admin_user(
    current_user: AuthUserResponse = Depends(get_current_user),
) -> AuthUserResponse:
    if not has_permission(current_user.rol_codigo, "users.manage"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede realizar esta acción.",
        )
    return current_user


def require_permission(permission: str):
    def dependency(
        current_user: AuthUserResponse = Depends(get_current_user),
    ) -> AuthUserResponse:
        if not has_permission(current_user.rol_codigo, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permisos para realizar esta acción.",
            )
        return current_user

    return dependency


def require_any_permission(*permissions: str):
    def dependency(
        current_user: AuthUserResponse = Depends(get_current_user),
    ) -> AuthUserResponse:
        if not has_any_permission(current_user.rol_codigo, *permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permisos para realizar esta acción.",
            )
        return current_user

    return dependency
