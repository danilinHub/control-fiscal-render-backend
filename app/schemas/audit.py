from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AuditLogItemResponse(BaseModel):
    id: int
    tabla_afectada: str | None = None
    registro_id: int | None = None
    campo: str | None = None
    valor_anterior: str | None = None
    valor_nuevo: str | None = None
    usuario_id: int | None = None
    usuario_nombre: str | None = None
    usuario_email: str | None = None
    fecha: datetime | None = None


class AuditLogListResponse(BaseModel):
    total: int = 0
    page: int = 1
    page_size: int = 50
    total_pages: int = 1
    items: list[AuditLogItemResponse] = Field(default_factory=list)

