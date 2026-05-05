from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps.auth import get_current_user
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.schemas.dashboard import DashboardResponse
from app.services.dashboard import DashboardOverviewService


router = APIRouter(prefix="/dashboard", tags=["dashboard"])
service = DashboardOverviewService()


@router.get("/resumen", response_model=DashboardResponse)
def get_dashboard_overview(
    dias: int = Query(default=30, ge=1, le=365),
    critico_dias: int = Query(default=7, ge=0, le=90),
    limite: int = Query(default=12, ge=1, le=200),
    incluir_vencidos: bool = Query(default=False),
    tipo_proceso: str | None = Query(default=None),
    _: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    return service.build_dashboard_overview(
        db=db,
        window_days=dias,
        critical_days=critico_dias,
        limit=limite,
        include_overdue=incluir_vencidos,
        tipo_proceso=tipo_proceso,
    )
