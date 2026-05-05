from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps.auth import require_permission
from app.db.session import get_db
from app.schemas.audit import AuditLogListResponse
from app.schemas.auth import AuthUserResponse
from app.services.audit_log import AuditLogService


router = APIRouter(
    prefix="/auditoria",
    tags=["auditoria"],
    dependencies=[Depends(require_permission("audit.view"))],
)
service = AuditLogService()


@router.get("", response_model=AuditLogListResponse)
def list_audit_events(
    table_name: str | None = Query(default=None, alias="tabla"),
    user_id: int | None = Query(default=None, alias="usuario_id"),
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    _: AuthUserResponse = Depends(require_permission("audit.view")),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    return service.list_events(
        db,
        table_name=table_name,
        user_id=user_id,
        q=q,
        page=page,
        limit=limit,
    )
