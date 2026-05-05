from __future__ import annotations

from datetime import datetime
from difflib import SequenceMatcher
import re
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import EntidadAfectada, Proceso
from app.schemas.entities import (
    EntityActionResponse,
    EntityCreateRequest,
    EntityDeleteResponse,
    EntityDuplicateCandidate,
    EntityDuplicateGroup,
    EntityDuplicateListResponse,
    EntityListResponse,
    EntityMergeRequest,
    EntityMergeResponse,
    EntityResponse,
    EntityRestoreResponse,
    EntityUpdateRequest,
)
from app.services.audit_log import AuditLogService


BASE_ENTITIES: list[dict[str, str]] = [
    {"nit": "901605212", "nombre": "EMPRESA DE SERVICIOS PUBLICOS MIXTA CIUDAD MODERNA S.A.S"},
    {"nit": "900323358", "nombre": "SOCIEDAD SISTEMA ESTRATEGICO DE TRANSPORTE PUBLICO MOVIL"},
    {"nit": "891580006", "nombre": "ALCALDIA DE POPAYAN"},
    {"nit": "891580002", "nombre": "HOSPITAL UNIVERSITARIO SAN JOSE DE POPAYAN"},
    {"nit": "891502163", "nombre": "EMPRESA DE TELECOMUNICACIONES DE POPAYAN EMTEL"},
    {"nit": "891500117", "nombre": "ACUEDUCTO Y ALCANTARILLADO DE POPAYAN E.S.P"},
    {"nit": "817005028", "nombre": "CONCEJO MUNICIPAL DE POPAYAN"},
    {"nit": "817005018", "nombre": "PERSONERIA MUNICIPAL DE POPAYAN"},
    {"nit": "800253040", "nombre": "CENTRO DE DIAGNOSTICO AUTOMOTOR DE POPAYAN"},
]

ENTITY_STOP_WORDS = {"DE", "DEL", "LA", "EL", "LOS", "LAS", "Y"}
ENTITY_LEGAL_TOKENS = {"S", "SA", "SAS", "LTDA", "E", "ESP", "ESE"}
ENTITY_COMMON_REPLACEMENTS = {
    "DDE": "DE",
    "AUTOMOTRO": "AUTOMOTOR",
    "POPAYANCAUCA": "POPAYAN CAUCA",
}
audit_log_service = AuditLogService()


class EntityManagementService:
    def list_entities(self, db: Session, *, include_inactive: bool = False) -> EntityListResponse:
        query = select(EntidadAfectada).where(EntidadAfectada.merged_into_id.is_(None))
        if not include_inactive:
            query = query.where(EntidadAfectada.activa.is_(True))
        items = db.scalars(query.order_by(EntidadAfectada.nombre.asc())).all()
        serialized = [self.to_response(item) for item in items]
        return EntityListResponse(total=len(serialized), items=serialized)

    def list_duplicate_groups(self, db: Session) -> EntityDuplicateListResponse:
        items = db.scalars(
            select(EntidadAfectada).order_by(EntidadAfectada.nombre.asc(), EntidadAfectada.id.asc())
        ).all()
        process_counts = dict(
            db.execute(
                select(Proceso.entidad_afectada_id, func.count(Proceso.id))
                .group_by(Proceso.entidad_afectada_id)
            ).all()
        )
        groups = self._build_duplicate_groups(items, process_counts)
        return EntityDuplicateListResponse(total_groups=len(groups), groups=groups)

    def create_entity(
        self,
        db: Session,
        payload: EntityCreateRequest,
        *,
        actor_user_id: int | None = None,
    ) -> EntityActionResponse:
        nombre = self._normalize_name(payload.nombre)
        nit = self._normalize_nit(payload.nit)
        existing = self._find_by_name(db, nombre)
        if existing is not None:
            if not existing.activa:
                existing.activa = True
                existing.eliminado_at = None
                existing.merged_into_id = None
                existing.nit = nit or existing.nit
                audit_log_service.log_event(
                    db,
                    table_name="entidades_afectadas",
                    record_id=int(existing.id),
                    action="evento.restauracion",
                    summary=f"Entidad restaurada desde la creación: {existing.nombre}.",
                    actor_user_id=actor_user_id,
                )
                db.commit()
                db.refresh(existing)
                return EntityActionResponse(
                    message=f"Se restauró la entidad {existing.nombre}.",
                    item=self.to_response(existing),
                )
            raise ValueError("Ya existe una entidad afectada con ese nombre.")

        entity = EntidadAfectada(nombre=nombre, nit=nit, activa=True, eliminado_at=None, merged_into_id=None)
        db.add(entity)
        try:
            db.flush()
            audit_log_service.log_event(
                db,
                table_name="entidades_afectadas",
                record_id=int(entity.id),
                action="evento.creacion",
                summary=f"Entidad creada: {entity.nombre}.",
                actor_user_id=actor_user_id,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("No fue posible crear la entidad afectada.") from exc
        db.refresh(entity)
        return EntityActionResponse(
            message=f"Se creó la entidad {entity.nombre}.",
            item=self.to_response(entity),
        )

    def update_entity(
        self,
        db: Session,
        *,
        entity_id: int,
        payload: EntityUpdateRequest,
        actor_user_id: int | None = None,
    ) -> EntityActionResponse | None:
        entity = db.get(EntidadAfectada, entity_id)
        if entity is None:
            return None

        nombre = self._normalize_name(payload.nombre)
        nit = self._normalize_nit(payload.nit)
        existing = db.scalar(
            select(EntidadAfectada).where(
                func.lower(EntidadAfectada.nombre) == nombre.lower(),
                EntidadAfectada.id != entity_id,
            )
        )
        if existing is not None and existing.activa:
            raise ValueError("Ya existe otra entidad afectada con ese nombre.")

        entity.nombre = nombre
        entity.nit = nit
        entity.activa = True
        entity.eliminado_at = None
        entity.merged_into_id = None
        try:
            audit_log_service.log_event(
                db,
                table_name="entidades_afectadas",
                record_id=int(entity.id),
                action="evento.actualizacion",
                summary=f"Entidad actualizada: {entity.nombre}.",
                actor_user_id=actor_user_id,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("No fue posible actualizar la entidad afectada.") from exc
        db.refresh(entity)
        return EntityActionResponse(
            message=f"Se actualizó la entidad {entity.nombre}.",
            item=self.to_response(entity),
        )

    def delete_entity(
        self,
        db: Session,
        *,
        entity_id: int,
        actor_user_id: int | None = None,
    ) -> EntityDeleteResponse | None:
        entity = db.get(EntidadAfectada, entity_id)
        if entity is None:
            return None

        entity_name = entity.nombre
        if entity.activa is False:
            return EntityDeleteResponse(message=f"La entidad {entity_name} ya estaba en papelera.")
        entity.activa = False
        entity.eliminado_at = datetime.now()
        entity.merged_into_id = None
        audit_log_service.log_event(
            db,
            table_name="entidades_afectadas",
            record_id=int(entity.id),
            action="evento.eliminacion_logica",
            summary=f"Entidad enviada a papelera: {entity_name}.",
            actor_user_id=actor_user_id,
        )
        db.commit()
        return EntityDeleteResponse(message=f"La entidad {entity_name} fue enviada a papelera.")

    def restore_entity(
        self,
        db: Session,
        *,
        entity_id: int,
        actor_user_id: int | None = None,
    ) -> EntityRestoreResponse | None:
        entity = db.get(EntidadAfectada, entity_id)
        if entity is None:
            return None

        if entity.activa is True:
            return EntityRestoreResponse(
                message=f"La entidad {entity.nombre} ya estaba activa.",
                item=self.to_response(entity),
            )
        entity.activa = True
        entity.eliminado_at = None
        entity.merged_into_id = None
        audit_log_service.log_event(
            db,
            table_name="entidades_afectadas",
            record_id=int(entity.id),
            action="evento.restauracion",
            summary=f"Entidad restaurada: {entity.nombre}.",
            actor_user_id=actor_user_id,
        )
        db.commit()
        db.refresh(entity)
        return EntityRestoreResponse(
            message=f"La entidad {entity.nombre} fue restaurada.",
            item=self.to_response(entity),
        )

    def merge_entities(
        self,
        db: Session,
        *,
        payload: EntityMergeRequest,
        actor_user_id: int | None = None,
    ) -> EntityMergeResponse:
        if payload.primary_entity_id == payload.duplicate_entity_id:
            raise ValueError("La entidad principal y la entidad a fusionar no pueden ser la misma.")

        primary = db.get(EntidadAfectada, payload.primary_entity_id)
        duplicate = db.get(EntidadAfectada, payload.duplicate_entity_id)
        if primary is None or duplicate is None:
            raise ValueError("No fue posible encontrar ambas entidades para la fusión.")
        if duplicate.merged_into_id:
            raise ValueError("La entidad secundaria ya está fusionada en otra entidad.")

        final_name = (
            self._normalize_name(payload.primary_name)
            if payload.primary_name and not payload.keep_primary_name
            else primary.nombre
        )
        final_nit = self._normalize_nit(payload.primary_nit) or primary.nit or duplicate.nit
        conflicting = db.scalar(
            select(EntidadAfectada).where(
                func.lower(EntidadAfectada.nombre) == final_name.lower(),
                EntidadAfectada.id.notin_([primary.id, duplicate.id]),
            )
        )
        if conflicting is not None and conflicting.activa:
            raise ValueError("Ya existe otra entidad activa con ese nombre final.")

        moved_processes = 0
        related_processes = db.scalars(
            select(Proceso).where(Proceso.entidad_afectada_id == duplicate.id)
        ).all()
        for process in related_processes:
            process.entidad_afectada_id = primary.id
            moved_processes += 1

        primary.nombre = final_name
        primary.nit = final_nit
        primary.activa = True
        primary.eliminado_at = None
        primary.merged_into_id = None

        duplicate.activa = False
        duplicate.eliminado_at = datetime.now()
        duplicate.merged_into_id = primary.id

        try:
            audit_log_service.log_many(
                db,
                [
                    {
                        "table_name": "entidades_afectadas",
                        "record_id": int(primary.id),
                        "action": "evento.fusion_principal",
                        "summary": (
                            f'Entidad principal consolidada: {primary.nombre}. '
                            f'Procesos movidos desde "{duplicate.nombre}": {moved_processes}.'
                        ),
                        "actor_user_id": actor_user_id,
                    },
                    {
                        "table_name": "entidades_afectadas",
                        "record_id": int(duplicate.id),
                        "action": "evento.fusion_secundaria",
                        "summary": f'Entidad fusionada dentro de "{primary.nombre}".',
                        "actor_user_id": actor_user_id,
                    },
                ],
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("No fue posible fusionar las entidades afectadas.") from exc

        db.refresh(primary)
        db.refresh(duplicate)
        return EntityMergeResponse(
            message=(
                f'Se fusionó "{duplicate.nombre}" dentro de "{primary.nombre}". '
                f"Procesos movidos: {moved_processes}."
            ),
            primary=self.to_response(primary),
            merged=self.to_response(duplicate),
            moved_processes=moved_processes,
        )

    def seed_base_entities(self, db: Session) -> tuple[int, int]:
        created = 0
        updated = 0
        for row in BASE_ENTITIES:
            nombre = self._normalize_name(row["nombre"])
            nit = (row.get("nit") or "").strip() or None
            entity = None
            if nit:
                entity = db.scalar(select(EntidadAfectada).where(EntidadAfectada.nit == nit))
            if entity is None:
                entity = self._find_by_name(db, nombre)
            if entity is None:
                entity = EntidadAfectada(nombre=nombre, nit=nit, merged_into_id=None)
                db.add(entity)
                created += 1
                continue
            changed = False
            if entity.nombre != nombre:
                entity.nombre = nombre
                changed = True
            if nit and entity.nit != nit:
                entity.nit = nit
                changed = True
            if entity.merged_into_id is not None:
                entity.merged_into_id = None
                changed = True
            if changed:
                updated += 1
        db.commit()
        return created, updated

    def to_response(self, entity: EntidadAfectada) -> EntityResponse:
        return EntityResponse(
            id=int(entity.id),
            nombre=entity.nombre,
            nit=entity.nit,
            activa=bool(entity.activa),
            eliminado_at=entity.eliminado_at,
            merged_into_id=entity.merged_into_id,
            created_at=entity.created_at,
        )

    @staticmethod
    def _normalize_name(value: str) -> str:
        cleaned = " ".join((value or "").split()).strip()
        if len(cleaned) < 3:
            raise ValueError("Debes indicar un nombre válido para la entidad afectada.")
        return cleaned

    @staticmethod
    def _normalize_nit(value: str | None) -> str | None:
        cleaned = (value or "").strip()
        return cleaned or None

    @staticmethod
    def _find_by_name(db: Session, name: str) -> EntidadAfectada | None:
        return db.scalar(
            select(EntidadAfectada).where(func.lower(EntidadAfectada.nombre) == name.lower())
        )

    def _build_duplicate_groups(
        self,
        items: list[EntidadAfectada],
        process_counts: dict[int | None, int],
    ) -> list[EntityDuplicateGroup]:
        indexed = {
            int(entity.id): {
                "entity": entity,
                "name_key": self._normalize_duplicate_key(entity.nombre),
                "token_key": self._build_token_key(entity.nombre),
            }
            for entity in items
            if entity.merged_into_id is None
        }

        adjacency: dict[int, list[tuple[int, str, float]]] = {entity_id: [] for entity_id in indexed}

        def link_entities(left_id: int, right_id: int, reason: str, score: float) -> None:
            adjacency.setdefault(left_id, []).append((right_id, reason, score))
            adjacency.setdefault(right_id, []).append((left_id, reason, score))

        nit_groups: dict[str, list[int]] = {}
        for entity_id, row in indexed.items():
            nit = (row["entity"].nit or "").strip()
            if nit:
                nit_groups.setdefault(nit, []).append(entity_id)
        for nit, entity_ids in nit_groups.items():
            if len(entity_ids) < 2:
                continue
            for index, entity_id in enumerate(entity_ids):
                for other_id in entity_ids[index + 1 :]:
                    link_entities(entity_id, other_id, "Mismo NIT", 1.0)

        entity_ids = list(indexed.keys())
        for index, current_id in enumerate(entity_ids):
            current = indexed[current_id]
            for other_id in entity_ids[index + 1 :]:
                other = indexed[other_id]
                reason, score = self._compare_entities(
                    current_name=current["entity"].nombre,
                    other_name=other["entity"].nombre,
                    current_key=current["name_key"],
                    other_key=other["name_key"],
                    current_token_key=current["token_key"],
                    other_token_key=other["token_key"],
                )
                if reason is None:
                    continue
                link_entities(current_id, other_id, reason, score)

        groups: list[EntityDuplicateGroup] = []
        visited: set[int] = set()
        for root_id in entity_ids:
            if root_id in visited or not adjacency.get(root_id):
                continue
            stack = [root_id]
            component: list[int] = []
            while stack:
                current_id = stack.pop()
                if current_id in visited:
                    continue
                visited.add(current_id)
                component.append(current_id)
                for neighbor_id, _, _ in adjacency.get(current_id, []):
                    if neighbor_id not in visited:
                        stack.append(neighbor_id)

            if len(component) < 2:
                continue

            reason_by_id: dict[int, str] = {}
            score_by_id: dict[int, float] = {}
            reason_frequency: dict[str, int] = {}

            for entity_id in component:
                for _, reason, score in adjacency.get(entity_id, []):
                    if score > score_by_id.get(entity_id, 0):
                        score_by_id[entity_id] = score
                        reason_by_id[entity_id] = reason
                    reason_frequency[reason] = reason_frequency.get(reason, 0) + 1

            ordered_entities = sorted(
                [indexed[entity_id]["entity"] for entity_id in component],
                key=lambda entity: (
                    0 if entity.activa else 1,
                    -(process_counts.get(entity.id, 0)),
                    -len((entity.nombre or "").strip()),
                    int(entity.id),
                ),
            )
            primary = ordered_entities[0]
            primary_id = int(primary.id)
            group_reason = max(
                reason_frequency.items(),
                key=lambda item: (item[1], 1 if item[0] == "Mismo NIT" else 0, item[0]),
            )[0]
            group_key = f"group:{'-'.join(str(entity.id) for entity in ordered_entities)}"
            groups.append(
                EntityDuplicateGroup(
                    key=group_key,
                    suggested_primary_id=primary_id,
                    suggested_primary_name=primary.nombre,
                    reason=group_reason,
                    items=[
                        EntityDuplicateCandidate(
                            id=int(entity.id),
                            nombre=entity.nombre,
                            nit=entity.nit,
                            activa=bool(entity.activa),
                            merged_into_id=entity.merged_into_id,
                            procesos_relacionados=process_counts.get(entity.id, 0),
                            similarity_score=round(
                                1.0 if int(entity.id) == primary_id else score_by_id.get(int(entity.id), 0.92),
                                3,
                            ),
                            duplicate_reason=(
                                "Entidad principal sugerida"
                                if int(entity.id) == primary_id
                                else reason_by_id.get(int(entity.id), group_reason)
                            ),
                        )
                        for entity in ordered_entities
                    ],
                )
            )

        groups.sort(key=lambda item: (-len(item.items), item.suggested_primary_name))
        return groups

    def _compare_entities(
        self,
        *,
        current_name: str,
        other_name: str,
        current_key: str,
        other_key: str,
        current_token_key: str,
        other_token_key: str,
    ) -> tuple[str | None, float]:
        if current_key and current_key == other_key:
            return "Nombre normalizado idéntico", 1.0
        if current_token_key and current_token_key == other_token_key:
            return "Mismos términos principales", 0.98
        similarity = SequenceMatcher(None, current_key, other_key).ratio()
        if similarity >= 0.91:
            return "Variante de escritura muy cercana", similarity
        token_similarity = SequenceMatcher(None, current_token_key, other_token_key).ratio()
        if current_token_key and other_token_key and token_similarity >= 0.9:
            return "Términos principales muy parecidos", token_similarity
        return None, similarity

    def _normalize_duplicate_key(self, value: str) -> str:
        text_value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
        text_value = text_value.upper()
        for origin, replacement in ENTITY_COMMON_REPLACEMENTS.items():
            text_value = text_value.replace(origin, replacement)
        text_value = re.sub(r"[^A-Z0-9]+", " ", text_value)
        return " ".join(text_value.split())

    def _build_token_key(self, value: str) -> str:
        normalized = self._normalize_duplicate_key(value)
        tokens = [
            token
            for token in normalized.split()
            if token not in ENTITY_STOP_WORDS and token not in ENTITY_LEGAL_TOKENS and len(token) > 1
        ]
        return " ".join(tokens)
