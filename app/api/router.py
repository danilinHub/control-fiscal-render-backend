from fastapi import APIRouter

from app.api.v1.endpoints.audit import router as audit_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.alerts import router as alerts_router
from app.api.v1.endpoints.backups import router as backups_router
from app.api.v1.endpoints.dashboard import router as dashboard_router
from app.api.v1.endpoints.entities import router as entities_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.imports import router as imports_router
from app.api.v1.endpoints.processes import router as processes_router


api_router = APIRouter()
api_router.include_router(audit_router)
api_router.include_router(auth_router)
api_router.include_router(alerts_router)
api_router.include_router(backups_router)
api_router.include_router(dashboard_router)
api_router.include_router(entities_router)
api_router.include_router(health_router)
api_router.include_router(imports_router)
api_router.include_router(processes_router)
