from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps.auth import (
    SESSION_USER_KEY,
    get_current_user,
    get_current_user_optional,
    require_permission,
)
from app.db.session import get_db
from app.schemas.auth import (
    AuthPasswordUpdateRequest,
    AuthUserActionResponse,
    AuthUserCreateRequest,
    AuthUserListResponse,
    AuthUserResponse,
    AuthUserUpdateRequest,
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    SelfPasswordUpdateRequest,
    SelfProfileUpdateRequest,
    SessionResponse,
)
from app.services.auth import AuthSecurityError, AuthService


router = APIRouter(prefix="/auth", tags=["auth"])
service = AuthService()


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> LoginResponse:
    try:
        user = service.authenticate(db, email=payload.email, password=payload.password)
    except AuthSecurityError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    session_user = service.to_response(user)
    request.session.clear()
    request.session[SESSION_USER_KEY] = session_user.id
    service.record_login(db, user_id=session_user.id)

    return LoginResponse(
        message=f"Bienvenido, {session_user.nombre}.",
        user=session_user,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    db: Session = Depends(get_db),
    current_user: AuthUserResponse | None = Depends(get_current_user_optional),
) -> LogoutResponse:
    if current_user is not None:
        service.record_logout(db, user_id=current_user.id)
    request.session.clear()
    return LogoutResponse(message="Sesión cerrada correctamente.")


@router.get("/me", response_model=SessionResponse)
def get_session(
    current_user: AuthUserResponse = Depends(get_current_user),
) -> SessionResponse:
    return SessionResponse(user=current_user)


@router.put("/me", response_model=AuthUserActionResponse)
def update_my_profile(
    payload: SelfProfileUpdateRequest,
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthUserActionResponse:
    try:
        user = service.update_self_profile(
            db,
            user_id=current_user.id,
            payload=payload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    return AuthUserActionResponse(
        message="Tu perfil fue actualizado correctamente.",
        user=service.to_response(user),
    )


@router.put("/me/password", response_model=AuthUserActionResponse)
def update_my_password(
    payload: SelfPasswordUpdateRequest,
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthUserActionResponse:
    try:
        user = service.update_self_password(
            db,
            user_id=current_user.id,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    return AuthUserActionResponse(
        message="Tu contraseña fue actualizada correctamente.",
        user=service.to_response(user),
    )


@router.get("/usuarios", response_model=AuthUserListResponse)
def list_active_users(
    _: AuthUserResponse = Depends(require_permission("users.view")),
    db: Session = Depends(get_db),
) -> AuthUserListResponse:
    items = service.list_users(db)
    return AuthUserListResponse(total=len(items), items=items)


@router.post("/usuarios", response_model=AuthUserActionResponse)
def create_user(
    payload: AuthUserCreateRequest,
    current_user: AuthUserResponse = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> AuthUserActionResponse:
    try:
        user = service.create_user(db, payload, actor_user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return AuthUserActionResponse(
        message=f"Se creó el usuario {user.nombre}.",
        user=service.to_response(user),
    )


@router.put("/usuarios/{user_id}", response_model=AuthUserActionResponse)
def update_user(
    user_id: int,
    payload: AuthUserUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> AuthUserActionResponse:
    try:
        user = service.update_user(
            db,
            user_id=user_id,
            payload=payload,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    return AuthUserActionResponse(
        message=f"Se actualizó el usuario {user.nombre}.",
        user=service.to_response(user),
    )


@router.put("/usuarios/{user_id}/password", response_model=AuthUserActionResponse)
def update_user_password(
    user_id: int,
    payload: AuthPasswordUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> AuthUserActionResponse:
    try:
        user = service.update_password(
            db,
            user_id=user_id,
            password=payload.password,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    return AuthUserActionResponse(
        message=f"Se actualizó la contraseña de {user.nombre}.",
        user=service.to_response(user),
    )


@router.post("/usuarios/{user_id}/desbloquear", response_model=AuthUserActionResponse)
def unlock_user(
    user_id: int,
    current_user: AuthUserResponse = Depends(require_permission("users.unlock")),
    db: Session = Depends(get_db),
) -> AuthUserActionResponse:
    user = service.unlock_user(
        db,
        user_id=user_id,
        actor_user_id=current_user.id,
    )
    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    return AuthUserActionResponse(
        message=f"Se desbloqueó la cuenta de {user.nombre}.",
        user=service.to_response(user),
    )


@router.get("/login-state", response_model=SessionResponse | None, include_in_schema=False)
def get_login_state(
    current_user: AuthUserResponse | None = Depends(get_current_user_optional),
) -> SessionResponse | None:
    if current_user is None:
        return None
    return SessionResponse(user=current_user)
