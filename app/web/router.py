from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.security import has_permission
from app.db.session import SessionLocal
from app.models import Usuario


WEB_ROOT = Path(__file__).resolve().parent
STATIC_ROOT = WEB_ROOT / "static"

web_router = APIRouter()


def _is_authenticated(request: Request) -> bool:
    return bool(request.session.get("user_id"))


def _has_permission(request: Request, permission: str) -> bool:
    user_id = request.session.get("user_id")
    if not user_id:
        return False

    db: Session = SessionLocal()
    try:
        user = db.get(Usuario, int(user_id))
        return bool(user and user.activo and has_permission(user.rol, permission))
    finally:
        db.close()


@web_router.get("/", include_in_schema=False, response_model=None)
def redirect_root(request: Request) -> RedirectResponse:
    return RedirectResponse(url="/dashboard" if _is_authenticated(request) else "/login", status_code=307)


@web_router.get("/login", include_in_schema=False, response_model=None)
def login_page(request: Request) -> FileResponse | RedirectResponse:
    if _is_authenticated(request):
        return RedirectResponse(url="/dashboard", status_code=307)
    return FileResponse(STATIC_ROOT / "login.html")


@web_router.get("/dashboard", include_in_schema=False, response_model=None)
def overview_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    return FileResponse(STATIC_ROOT / "dashboard-overview.html")


@web_router.get("/dashboard/alertas", include_in_schema=False, response_model=None)
def alerts_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    return FileResponse(STATIC_ROOT / "alerts-dashboard.html")


@web_router.get("/procesos", include_in_schema=False, response_model=None)
def processes_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    return FileResponse(STATIC_ROOT / "processes-dashboard.html")


@web_router.get("/perfil", include_in_schema=False, response_model=None)
def profile_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    return FileResponse(STATIC_ROOT / "profile-dashboard.html")


@web_router.get("/usuarios", include_in_schema=False, response_model=None)
def users_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    if not _has_permission(request, "users.view"):
        return RedirectResponse(url="/dashboard", status_code=307)
    return FileResponse(STATIC_ROOT / "users-dashboard.html")


@web_router.get("/entidades", include_in_schema=False, response_model=None)
def entities_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    if not _has_permission(request, "entities.view"):
        return RedirectResponse(url="/dashboard", status_code=307)
    return FileResponse(STATIC_ROOT / "entities-dashboard.html")


@web_router.get("/auditoria", include_in_schema=False, response_model=None)
def audit_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    if not _has_permission(request, "audit.view"):
        return RedirectResponse(url="/dashboard", status_code=307)
    return FileResponse(STATIC_ROOT / "audit-dashboard.html")


@web_router.get("/respaldos", include_in_schema=False, response_model=None)
def backups_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    if not _has_permission(request, "backups.view"):
        return RedirectResponse(url="/dashboard", status_code=307)
    return FileResponse(STATIC_ROOT / "backups-dashboard.html")


@web_router.get("/papelera", include_in_schema=False, response_model=None)
def trash_dashboard(request: Request) -> FileResponse | RedirectResponse:
    if not _is_authenticated(request):
        return RedirectResponse(url="/login", status_code=307)
    if not _has_permission(request, "trash.view"):
        return RedirectResponse(url="/dashboard", status_code=307)
    return FileResponse(STATIC_ROOT / "trash-dashboard.html")
