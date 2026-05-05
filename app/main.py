from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.db.base import Base
from app.db.runtime_schema import ensure_runtime_schema
from app.db.session import engine
from app.services.alerts.email_scheduler import EmailNotificationScheduler
from app.services.backups.backup_scheduler import DatabaseBackupScheduler
from app.web import STATIC_ROOT, web_router


settings = get_settings()
scheduler = EmailNotificationScheduler()
backup_scheduler = DatabaseBackupScheduler()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
    ensure_runtime_schema(engine)
    if settings.enable_background_schedulers:
        await scheduler.start()
        await backup_scheduler.start()
    yield
    if settings.enable_background_schedulers:
        await scheduler.stop()
        await backup_scheduler.stop()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    session_cookie=settings.session_cookie_name,
    max_age=settings.session_max_age_seconds,
    same_site=settings.session_same_site,
    https_only=settings.session_https_only,
)

if settings.trusted_hosts and "*" not in settings.trusted_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(api_router, prefix=settings.api_v1_prefix)
app.include_router(web_router)
app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")
