from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class EntityResponse(BaseModel):
    id: int
    nombre: str
    nit: str | None = None
    activa: bool = True
    eliminado_at: datetime | None = None
    merged_into_id: int | None = None
    created_at: datetime | None = None


class EntityListResponse(BaseModel):
    total: int = 0
    items: list[EntityResponse]


class EntityCreateRequest(BaseModel):
    nombre: str = Field(min_length=3, max_length=255)
    nit: str | None = Field(default=None, max_length=50)


class EntityUpdateRequest(BaseModel):
    nombre: str = Field(min_length=3, max_length=255)
    nit: str | None = Field(default=None, max_length=50)


class EntityActionResponse(BaseModel):
    ok: bool = True
    message: str
    item: EntityResponse


class EntityDeleteResponse(BaseModel):
    ok: bool = True
    message: str


class EntityRestoreResponse(BaseModel):
    ok: bool = True
    message: str
    item: EntityResponse


class EntityDuplicateCandidate(BaseModel):
    id: int
    nombre: str
    nit: str | None = None
    activa: bool = True
    merged_into_id: int | None = None
    procesos_relacionados: int = 0
    similarity_score: float = 1.0
    duplicate_reason: str


class EntityDuplicateGroup(BaseModel):
    key: str
    suggested_primary_id: int
    suggested_primary_name: str
    reason: str
    items: list[EntityDuplicateCandidate] = Field(default_factory=list)


class EntityDuplicateListResponse(BaseModel):
    total_groups: int = 0
    groups: list[EntityDuplicateGroup] = Field(default_factory=list)


class EntityMergeRequest(BaseModel):
    primary_entity_id: int
    duplicate_entity_id: int
    keep_primary_name: bool = True
    primary_name: str | None = Field(default=None, max_length=255)
    primary_nit: str | None = Field(default=None, max_length=50)


class EntityMergeResponse(BaseModel):
    ok: bool = True
    message: str
    primary: EntityResponse
    merged: EntityResponse
    moved_processes: int = 0
