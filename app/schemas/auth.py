from datetime import datetime

from pydantic import BaseModel, Field


class AuthUserResponse(BaseModel):
    id: int
    nombre: str
    email: str
    rol: str | None = None
    rol_codigo: str
    rol_nombre: str
    is_admin: bool = False
    permissions: list[str] = Field(default_factory=list)
    activo: bool = True
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    last_failed_login_at: datetime | None = None
    last_login_at: datetime | None = None
    is_locked: bool = False
    created_at: datetime | None = None


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)


class LoginResponse(BaseModel):
    ok: bool = True
    message: str
    user: AuthUserResponse


class SessionResponse(BaseModel):
    ok: bool = True
    user: AuthUserResponse


class LogoutResponse(BaseModel):
    ok: bool = True
    message: str


class AuthUserListResponse(BaseModel):
    total: int = 0
    items: list[AuthUserResponse]


class AuthUserCreateRequest(BaseModel):
    nombre: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    rol: str = Field(default="ANALISTA", min_length=4, max_length=100)
    activo: bool = True


class AuthUserUpdateRequest(BaseModel):
    nombre: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150)
    rol: str = Field(default="ANALISTA", min_length=4, max_length=100)
    activo: bool = True


class AuthPasswordUpdateRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class SelfProfileUpdateRequest(BaseModel):
    nombre: str = Field(min_length=3, max_length=150)
    email: str = Field(min_length=5, max_length=150)


class SelfPasswordUpdateRequest(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class AuthUserActionResponse(BaseModel):
    ok: bool = True
    message: str
    user: AuthUserResponse
