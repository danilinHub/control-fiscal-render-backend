from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps.auth import require_permission
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.schemas.backups import (
    BackupConfigActionResponse,
    BackupConfigResponse,
    BackupConfigUpdateRequest,
    BackupListResponse,
    BackupRestoreRequest,
    BackupRestoreResponse,
    BackupRunResponse,
)
from app.services.backups import DatabaseBackupService


router = APIRouter(prefix="/respaldos", tags=["respaldos"])
service = DatabaseBackupService()


@router.get("", response_model=BackupListResponse)
def list_backups(
    _: AuthUserResponse = Depends(require_permission("backups.view")),
    db: Session = Depends(get_db),
) -> BackupListResponse:
    return service.list_backups(db)


@router.get("/configuracion", response_model=BackupConfigResponse)
def get_backup_config(
    _: AuthUserResponse = Depends(require_permission("backups.view")),
    db: Session = Depends(get_db),
) -> BackupConfigResponse:
    return service.get_configuration(db)


@router.put("/configuracion", response_model=BackupConfigActionResponse)
def update_backup_config(
    payload: BackupConfigUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
) -> BackupConfigActionResponse:
    try:
        return service.update_configuration(
            db=db,
            auto_backup_enabled=payload.auto_backup_enabled,
            interval_hours=payload.interval_hours,
            retention_files=payload.retention_files,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/ejecutar", response_model=BackupRunResponse)
def run_backup_now(
    current_user: AuthUserResponse = Depends(require_permission("backups.manage")),
    db: Session = Depends(get_db),
) -> BackupRunResponse:
    try:
        return service.create_backup(
            db=db,
            actor_user_id=current_user.id,
            triggered_by="manual",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/restaurar", response_model=BackupRestoreResponse)
def restore_backup_now(
    payload: BackupRestoreRequest,
    current_user: AuthUserResponse = Depends(require_permission("backups.restore")),
    db: Session = Depends(get_db),
) -> BackupRestoreResponse:
    try:
        return service.restore_backup(
            db=db,
            filename=payload.filename,
            confirmation_text=payload.confirmation_text,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/archivo/{filename}", response_model=None)
def download_backup_file(
    filename: str,
    _: AuthUserResponse = Depends(require_permission("backups.view")),
) -> FileResponse:
    try:
        backup_path = service.resolve_backup_file(filename)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        backup_path,
        media_type="application/gzip",
        filename=backup_path.name,
    )
