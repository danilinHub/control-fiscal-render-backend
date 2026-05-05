from __future__ import annotations

from typing import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import HistorialCambio
from app.schemas.audit import AuditLogItemResponse, AuditLogListResponse


class AuditLogService:
    def log_event(
        self,
        db: Session,
        *,
        table_name: str,
        record_id: int | None,
        action: str,
        summary: str | None,
        actor_user_id: int | None,
        previous_value: str | None = None,
    ) -> HistorialCambio:
        event = HistorialCambio(
            tabla_afectada=table_name,
            registro_id=record_id,
            campo=action,
            valor_anterior=previous_value,
            valor_nuevo=summary,
            usuario_id=actor_user_id,
        )
        db.add(event)
        return event

    def log_many(self, db: Session, events: Iterable[dict]) -> None:
        for event in events:
            self.log_event(
                db,
                table_name=event.get("table_name") or "sistema",
                record_id=event.get("record_id"),
                action=event.get("action") or "evento.general",
                summary=event.get("summary"),
                actor_user_id=event.get("actor_user_id"),
                previous_value=event.get("previous_value"),
            )

    def list_events(
        self,
        db: Session,
        *,
        table_name: str | None = None,
        user_id: int | None = None,
        q: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> AuditLogListResponse:
        query = select(HistorialCambio).options(selectinload(HistorialCambio.usuario))
        count_query = select(func.count(HistorialCambio.id))

        filters = []
        if table_name:
            filters.append(HistorialCambio.tabla_afectada == table_name.strip())
        if user_id:
            filters.append(HistorialCambio.usuario_id == user_id)
        if q and q.strip():
            token = f"%{q.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(func.coalesce(HistorialCambio.tabla_afectada, "")).like(token),
                    func.lower(func.coalesce(HistorialCambio.campo, "")).like(token),
                    func.lower(func.coalesce(HistorialCambio.valor_anterior, "")).like(token),
                    func.lower(func.coalesce(HistorialCambio.valor_nuevo, "")).like(token),
                )
            )

        if filters:
            query = query.where(*filters)
            count_query = count_query.where(*filters)

        total = int(db.scalar(count_query) or 0)
        normalized_limit = max(1, min(int(limit or 50), 200))
        total_pages = max((total + normalized_limit - 1) // normalized_limit, 1)
        normalized_page = max(1, min(int(page or 1), total_pages))
        offset = (normalized_page - 1) * normalized_limit

        items = db.scalars(
            query.order_by(HistorialCambio.fecha.desc(), HistorialCambio.id.desc())
            .offset(offset)
            .limit(normalized_limit)
        ).all()

        return AuditLogListResponse(
            total=total,
            page=normalized_page,
            page_size=normalized_limit,
            total_pages=total_pages,
            items=[self.to_response(item) for item in items],
        )

    def to_response(self, item: HistorialCambio) -> AuditLogItemResponse:
        return AuditLogItemResponse(
            id=int(item.id),
            tabla_afectada=item.tabla_afectada,
            registro_id=int(item.registro_id) if item.registro_id is not None else None,
            campo=item.campo,
            valor_anterior=item.valor_anterior,
            valor_nuevo=item.valor_nuevo,
            usuario_id=int(item.usuario_id) if item.usuario_id is not None else None,
            usuario_nombre=item.usuario.nombre if item.usuario else None,
            usuario_email=item.usuario.email if item.usuario else None,
            fecha=item.fecha,
        )

