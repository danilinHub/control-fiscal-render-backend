from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class BackupFileItem(BaseModel):
    filename: str
    size_bytes: int
    size_label: str
    modified_at: datetime
    download_url: str


class BackupConfigResponse(BaseModel):
    auto_backup_enabled: bool
    interval_hours: int
    retention_files: int
    storage_dir: str
    last_run_at: datetime | None = None
    last_run_ok: bool | None = None
    last_run_message: str | None = None
    last_backup_filename: str | None = None
    last_restore_at: datetime | None = None
    last_restore_ok: bool | None = None
    last_restore_message: str | None = None
    last_restore_filename: str | None = None
    updated_at: datetime | None = None
    updated_by_name: str | None = None


class BackupConfigUpdateRequest(BaseModel):
    auto_backup_enabled: bool = True
    interval_hours: int = Field(default=24, ge=1, le=168)
    retention_files: int = Field(default=14, ge=1, le=180)


class BackupConfigActionResponse(BaseModel):
    message: str
    config: BackupConfigResponse


class BackupRunResponse(BaseModel):
    message: str
    file: BackupFileItem
    removed_files: list[str] = Field(default_factory=list)


class BackupRestoreRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    confirmation_text: str = Field(min_length=1, max_length=50)


class BackupRestoreResponse(BaseModel):
    message: str
    restored_file: BackupFileItem
    safety_backup_file: BackupFileItem
    removed_files: list[str] = Field(default_factory=list)


class BackupListResponse(BaseModel):
    config: BackupConfigResponse
    total: int
    items: list[BackupFileItem]
