from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps.auth import require_permission
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.schemas.entities import (
    EntityActionResponse,
    EntityCreateRequest,
    EntityDeleteResponse,
    EntityDuplicateListResponse,
    EntityListResponse,
    EntityMergeRequest,
    EntityMergeResponse,
    EntityRestoreResponse,
    EntityUpdateRequest,
)
from app.services.entities import EntityManagementService


router = APIRouter(
    prefix="/entidades-afectadas",
    tags=["entidades-afectadas"],
)
service = EntityManagementService()


@router.get("", response_model=EntityListResponse)
def list_entities(
    include_inactive: bool = Query(default=False),
    _: AuthUserResponse = Depends(require_permission("entities.view")),
    db: Session = Depends(get_db),
) -> EntityListResponse:
    return service.list_entities(db, include_inactive=include_inactive)


@router.get("/duplicados", response_model=EntityDuplicateListResponse)
def list_entity_duplicates(
    _: AuthUserResponse = Depends(require_permission("entities.manage")),
    db: Session = Depends(get_db),
) -> EntityDuplicateListResponse:
    return service.list_duplicate_groups(db)


@router.post("", response_model=EntityActionResponse)
def create_entity(
    payload: EntityCreateRequest,
    current_user: AuthUserResponse = Depends(require_permission("entities.manage")),
    db: Session = Depends(get_db),
) -> EntityActionResponse:
    try:
        return service.create_entity(db, payload, actor_user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{entity_id}", response_model=EntityActionResponse)
def update_entity(
    entity_id: int,
    payload: EntityUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("entities.manage")),
    db: Session = Depends(get_db),
) -> EntityActionResponse:
    try:
        result = service.update_entity(
            db,
            entity_id=entity_id,
            payload=payload,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Entidad afectada no encontrada.")
    return result


@router.delete("/{entity_id}", response_model=EntityDeleteResponse)
def delete_entity(
    entity_id: int,
    current_user: AuthUserResponse = Depends(require_permission("entities.manage")),
    db: Session = Depends(get_db),
) -> EntityDeleteResponse:
    try:
        result = service.delete_entity(db, entity_id=entity_id, actor_user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Entidad afectada no encontrada.")
    return result


@router.post("/{entity_id}/restaurar", response_model=EntityRestoreResponse)
def restore_entity(
    entity_id: int,
    current_user: AuthUserResponse = Depends(require_permission("entities.manage")),
    db: Session = Depends(get_db),
) -> EntityRestoreResponse:
    result = service.restore_entity(db, entity_id=entity_id, actor_user_id=current_user.id)
    if result is None:
        raise HTTPException(status_code=404, detail="Entidad afectada no encontrada.")
    return result


@router.post("/fusionar", response_model=EntityMergeResponse)
def merge_entities(
    payload: EntityMergeRequest,
    current_user: AuthUserResponse = Depends(require_permission("entities.merge")),
    db: Session = Depends(get_db),
) -> EntityMergeResponse:
    try:
        return service.merge_entities(db, payload=payload, actor_user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
