from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.core.security import role_label
from app.models import (
    CobroCoactivo,
    EntidadAfectada,
    EtapaProceso,
    EstadoProceso,
    Hallazgo,
    HistorialCambio,
    IndagacionPreliminar,
    NotificacionEmail,
    Observacion,
    Pasf,
    Proceso,
    ProcesoRelacion,
    PrfOrdinario,
    PrfVerbal,
    TipoProceso,
    Usuario,
)
from app.services.audit_log import AuditLogService
from app.schemas.processes import (
    CatalogOption,
    ChangeLogItem,
    ObservationItem,
    ProcessActionResponse,
    ProcessCatalogResponse,
    ProcessCreateRequest,
    ProcessDetailResponse,
    ProcessDeleteResponse,
    ProcessListItem,
    ProcessListResponse,
    ProcessObservationCreateRequest,
    ProcessRelationCreateRequest,
    ProcessRelationItem,
    ProcessRelationUpdateRequest,
    ResponsableWorkloadItem,
    ResponsableWorkloadResponse,
    ProcessStatusUpdateRequest,
    ProcessUpdateRequest,
    StageItem,
)


DEFAULT_ACTIVE_STATUS_CODES = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
DEFAULT_ACTIVE_STATUS_NAMES = ("En tramite", "En trámite", "Activo", "Abierto")
ARCHIVED_STATUS_CODES = ("ARCHIVADO", "CERRADO", "FINALIZADO", "TERMINADO")
TYPE_RELATION_MAP = {
    "HALLAZGO": ("hallazgo", "hallazgos"),
    "IP": ("indagacion_preliminar", "indagaciones_preliminares"),
    "PRF_ORDINARIO": ("prf_ordinario", "prf_ordinarios"),
    "PRF_VERBAL": ("prf_verbal", "prf_verbales"),
    "COBRO_COACTIVO": ("cobro_coactivo", "cobros_coactivos"),
    "PASF": ("pasf", "pasf"),
}
MODULE_MODEL_MAP = {
    "hallazgos": Hallazgo,
    "indagaciones_preliminares": IndagacionPreliminar,
    "prf_ordinarios": PrfOrdinario,
    "prf_verbales": PrfVerbal,
    "cobros_coactivos": CobroCoactivo,
    "pasf": Pasf,
}
REPORT_DATE_FIELD_LABELS = {
    "fecha_hecho": "Fecha del hecho",
    "fecha_inicio": "Fecha de inicio",
    "fecha_caducidad": "Fecha de caducidad",
    "fecha_prescripcion": "Fecha de prescripción",
    "updated_at": "Última actualización",
}
RELATION_TYPE_OPTIONS = {
    "RELACIONADO": "Relacionado",
    "ORIGEN": "Origen del caso",
    "DERIVADO": "Derivado a este caso",
    "ACUMULADO": "Acumulado con este caso",
    "SOPORTE": "Soporte o antecedente",
}
audit_log_service = AuditLogService()


class ProcessManagementService:
    def list_catalogs(self, db: Session) -> ProcessCatalogResponse:
        tipos = db.scalars(select(TipoProceso).order_by(TipoProceso.nombre.asc())).all()
        estados = db.scalars(select(EstadoProceso).order_by(EstadoProceso.nombre.asc())).all()
        responsables = db.scalars(
            select(Usuario).where(Usuario.activo.is_(True)).order_by(Usuario.nombre.asc())
        ).all()
        entidades = db.scalars(
            select(EntidadAfectada)
            .where(
                EntidadAfectada.activa.is_(True),
                EntidadAfectada.nit.is_not(None),
            )
            .order_by(EntidadAfectada.nombre.asc())
        ).all()
        if not entidades:
            entidades = db.scalars(
                select(EntidadAfectada)
                .where(EntidadAfectada.activa.is_(True))
                .order_by(EntidadAfectada.nombre.asc())
            ).all()
        return ProcessCatalogResponse(
            tipos_proceso=[
                CatalogOption(id=item.id, code=item.codigo, name=item.nombre) for item in tipos
            ],
            estados_proceso=[
                CatalogOption(id=item.id, code=item.codigo, name=item.nombre) for item in estados
            ],
            responsables=[
                CatalogOption(
                    id=item.id,
                    code=item.email,
                    name=item.nombre,
                    description=role_label(item.rol),
                )
                for item in responsables
            ],
            entidades_afectadas=[
                CatalogOption(id=item.id, code=item.nit or "", name=item.nombre) for item in entidades
            ],
        )

    def list_processes(
        self,
        db: Session,
        *,
        q: str | None = None,
        tipo_proceso: str | None = None,
        estado_proceso_id: int | None = None,
        responsable_id: int | None = None,
        entidad_id: int | None = None,
        fecha_campo: str | None = None,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
        scope: str | None = None,
        page: int = 1,
        limit: int = 100,
    ) -> ProcessListResponse:
        processes = self._filter_processes(
            db,
            q=q,
            tipo_proceso=tipo_proceso,
            estado_proceso_id=estado_proceso_id,
            responsable_id=responsable_id,
            entidad_id=entidad_id,
            fecha_campo=fecha_campo,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            scope=scope,
        )
        total = len(processes)
        normalized_page = max(page, 1)
        normalized_limit = max(limit, 1)
        total_pages = max((total + normalized_limit - 1) // normalized_limit, 1)
        if normalized_page > total_pages:
            normalized_page = total_pages
        start = (normalized_page - 1) * normalized_limit
        end = start + normalized_limit
        items = [self._to_process_list_item(process) for process in processes[start:end]]
        return ProcessListResponse(
            total=total,
            page=normalized_page,
            page_size=normalized_limit,
            total_pages=total_pages,
            items=items,
        )

    def list_responsable_workload(
        self,
        db: Session,
        *,
        q: str | None = None,
        tipo_proceso: str | None = None,
        estado_proceso_id: int | None = None,
        responsable_id: int | None = None,
        entidad_id: int | None = None,
        fecha_campo: str | None = None,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
        scope: str | None = None,
    ) -> ResponsableWorkloadResponse:
        processes = self._filter_processes(
            db,
            q=q,
            tipo_proceso=tipo_proceso,
            estado_proceso_id=estado_proceso_id,
            responsable_id=responsable_id,
            entidad_id=entidad_id,
            fecha_campo=fecha_campo,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            scope=scope,
        )

        buckets: dict[int | None, ResponsableWorkloadItem] = {}

        for process in processes:
            bucket_id = process.responsable_id
            if bucket_id not in buckets:
                buckets[bucket_id] = ResponsableWorkloadItem(
                    responsable_id=bucket_id,
                    responsable_nombre=process.responsable.nombre if process.responsable else "Sin responsable",
                    responsable_email=process.responsable.email if process.responsable else None,
                    rol_nombre=role_label(process.responsable.rol) if process.responsable else None,
                )

            item = buckets[bucket_id]
            item.total_procesos += 1

            if process.eliminado:
                item.en_papelera += 1
                continue

            if self._is_archived_process(process):
                item.archivados += 1
                continue

            item.activos += 1
            if self._is_process_overdue(process):
                item.vencidos += 1
            elif self._is_process_due_soon(process, days=7):
                item.proximos += 1

        items = sorted(
            buckets.values(),
            key=lambda item: (
                -(item.activos + item.vencidos + item.proximos),
                -item.vencidos,
                -item.total_procesos,
                item.responsable_nombre.lower(),
            ),
        )

        return ResponsableWorkloadResponse(
            generated_at=datetime.now(),
            total_responsables=len(items),
            total_procesos=len(processes),
            sin_responsable=sum(1 for process in processes if process.responsable_id is None),
            items=items,
        )

    def get_process_detail(self, db: Session, process_id: int) -> ProcessDetailResponse | None:
        process = self._get_process(db, process_id, include_deleted=True)
        if process is None:
            return None

        module_relation, module_table = self._resolve_module_mapping(process)
        module_detail = self._serialize_detail(getattr(process, module_relation, None))

        observations = db.scalars(
            select(Observacion)
            .where(Observacion.proceso_id == process.id)
            .order_by(Observacion.fecha.desc(), Observacion.id.desc())
        ).all()

        history_filters = [
            (HistorialCambio.tabla_afectada == "procesos") & (HistorialCambio.registro_id == process.id),
            (HistorialCambio.tabla_afectada == "etapas_proceso") & (HistorialCambio.registro_id == process.id),
        ]
        if module_table:
            history_filters.append(
                (HistorialCambio.tabla_afectada == module_table)
                & (HistorialCambio.registro_id == process.id)
            )
        history = db.scalars(
            select(HistorialCambio)
            .where(or_(*history_filters))
            .order_by(HistorialCambio.fecha.desc(), HistorialCambio.id.desc())
        ).all()

        related_processes = [
            self._to_process_list_item(item)
            for item in self._list_related_processes(db, process)
        ]
        manual_relations = self._list_manual_relations(db, process)

        statuses = db.scalars(select(EstadoProceso).order_by(EstadoProceso.nombre.asc())).all()
        responsables = db.scalars(
            select(Usuario).where(Usuario.activo.is_(True)).order_by(Usuario.nombre.asc())
        ).all()
        tipo_codigo = (process.tipo_proceso.codigo or "").upper()

        return ProcessDetailResponse(
            process=self._to_process_list_item(process),
            available_statuses=[
                CatalogOption(id=item.id, code=item.codigo, name=item.nombre) for item in statuses
            ],
            available_responsables=[
                CatalogOption(
                    id=item.id,
                    code=item.email,
                    name=item.nombre,
                    description=role_label(item.rol),
                )
                for item in responsables
            ],
            available_relation_types=[
                CatalogOption(id=index + 1, code=code, name=label)
                for index, (code, label) in enumerate(RELATION_TYPE_OPTIONS.items())
            ],
            module_table=module_table,
            module_detail=module_detail,
            can_transition_to_indagacion=(process.tipo_proceso.codigo or "").upper() == "HALLAZGO",
            can_transition_to_prf=tipo_codigo == "IP",
            can_transition_to_cobro=tipo_codigo in {"PRF_ORDINARIO", "PRF_VERBAL"},
            related_processes=related_processes,
            manual_relations=manual_relations,
            etapas=[
                StageItem(
                    id=stage.id,
                    nombre_etapa=stage.nombre_etapa,
                    fecha_inicio=stage.fecha_inicio,
                    fecha_limite=stage.fecha_limite,
                    fecha_cierre=stage.fecha_cierre,
                    estado=stage.estado,
                    dias_duracion=stage.dias_duracion,
                    observaciones=stage.observaciones,
                )
                for stage in sorted(process.etapas, key=lambda item: (item.fecha_limite or date.max, item.id))
            ],
            observaciones=[
                ObservationItem(
                    id=item.id,
                    modulo=item.modulo,
                    comentario=item.comentario,
                    tipo=item.tipo,
                    usuario_id=item.usuario_id,
                    importante=bool(item.importante),
                    fecha=item.fecha,
                )
                for item in observations
            ],
            historial=[
                ChangeLogItem(
                    id=item.id,
                    tabla_afectada=item.tabla_afectada,
                    registro_id=item.registro_id,
                    campo=item.campo,
                    valor_anterior=item.valor_anterior,
                    valor_nuevo=item.valor_nuevo,
                    usuario_id=item.usuario_id,
                    fecha=item.fecha,
                )
                for item in history
            ],
        )

    def create_process(
        self,
        db: Session,
        payload: ProcessCreateRequest,
    ) -> ProcessActionResponse:
        tipo = db.get(TipoProceso, payload.tipo_proceso_id)
        if tipo is None:
            raise ValueError("El tipo de proceso seleccionado no existe.")

        estado = self._resolve_state(db, payload.estado_proceso_id)
        entity = self._resolve_entity(db, payload.entidad_afectada, payload.entidad_afectada_nit)
        user_id = self._resolve_user_id(db, payload.usuario_id)
        numero_expediente = (payload.numero_expediente or "").strip()

        if not numero_expediente:
            raise ValueError("Debes indicar el número de expediente.")

        process = Proceso(
            tipo_proceso_id=tipo.id,
            estado_proceso_id=estado.id if estado else None,
            numero_expediente=numero_expediente,
            numero_expediente_relacionado=self._clean_text(payload.numero_expediente_relacionado),
            entidad_afectada_id=entity.id if entity else None,
            fecha_hecho=payload.fecha_hecho,
            fecha_inicio=payload.fecha_inicio,
            fecha_caducidad=payload.fecha_caducidad,
            fecha_prescripcion=payload.fecha_prescripcion,
            responsable_id=self._resolve_user_id(db, payload.responsable_id),
            observaciones=self._clean_text(payload.observaciones),
        )
        db.add(process)

        try:
            db.flush()
            self._ensure_module_detail(process)
            self._apply_module_detail(
                db=db,
                process=process,
                payload=payload.module_detail,
                user_id=user_id,
                create_mode=True,
            )
            self._record_process_event(
                db=db,
                process_id=process.id,
                action="evento.creacion",
                summary=f"Proceso creado manualmente como {tipo.nombre}.",
                user_id=user_id,
            )
            if process.observaciones:
                db.add(
                    Observacion(
                        proceso_id=process.id,
                        modulo=(self._resolve_module_mapping(process)[1] or "procesos").upper(),
                        comentario=process.observaciones,
                        tipo="GESTION",
                        usuario_id=user_id,
                        importante=True,
                    )
                )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError(
                "Ya existe un proceso con ese número de expediente para el tipo seleccionado."
            ) from exc

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible cargar el proceso creado.")

        return ProcessActionResponse(
            message=f"Se creó el proceso {process.numero_expediente}.",
            process=detail,
        )

    def update_process(
        self,
        db: Session,
        process_id: int,
        payload: ProcessUpdateRequest,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        user_id = self._resolve_user_id(db, payload.usuario_id)
        estado = self._resolve_state(db, payload.estado_proceso_id)
        entity = self._resolve_entity(db, payload.entidad_afectada, payload.entidad_afectada_nit)
        changes: list[tuple[str, str | None, str | None]] = []
        previous_expediente = process.numero_expediente
        numero_expediente = (payload.numero_expediente or "").strip()
        module_changes = 0

        if not numero_expediente:
            raise ValueError("Debes indicar el número de expediente.")

        self._apply_field_change(
            process,
            "numero_expediente",
            numero_expediente,
            changes,
        )
        self._apply_field_change(
            process,
            "numero_expediente_relacionado",
            self._clean_text(payload.numero_expediente_relacionado),
            changes,
        )
        self._apply_field_change(process, "entidad_afectada_id", entity.id if entity else None, changes)
        self._apply_field_change(process, "fecha_hecho", payload.fecha_hecho, changes)
        self._apply_field_change(process, "fecha_inicio", payload.fecha_inicio, changes)
        self._apply_field_change(process, "fecha_caducidad", payload.fecha_caducidad, changes)
        self._apply_field_change(process, "fecha_prescripcion", payload.fecha_prescripcion, changes)
        self._apply_field_change(
            process,
            "responsable_id",
            self._resolve_user_id(db, payload.responsable_id),
            changes,
        )
        self._apply_field_change(process, "observaciones", self._clean_text(payload.observaciones), changes)
        self._apply_field_change(process, "estado_proceso_id", estado.id if estado else None, changes)

        if (
            process.hallazgo is not None
            and process.hallazgo.numero_hallazgo == previous_expediente
            and process.numero_expediente != previous_expediente
        ):
            module_changes += 1
            self._record_module_change(
                db=db,
                table_name="hallazgos",
                process_id=process.id,
                field_name="numero_hallazgo",
                previous_value=previous_expediente,
                new_value=process.numero_expediente,
                user_id=user_id,
            )
            process.hallazgo.numero_hallazgo = process.numero_expediente

        module_changes += self._apply_module_detail(
            db=db,
            process=process,
            payload=payload.module_detail,
            user_id=user_id,
            create_mode=False,
        )

        try:
            for field_name, previous, current in changes:
                db.add(
                    HistorialCambio(
                        tabla_afectada="procesos",
                        registro_id=process.id,
                        campo=field_name,
                        valor_anterior=previous,
                        valor_nuevo=current,
                        usuario_id=user_id,
                    )
                )

            if changes or module_changes:
                self._record_process_event(
                    db=db,
                    process_id=process.id,
                    action="evento.actualizacion",
                    summary=(
                        f"Proceso actualizado manualmente. "
                        f"Cambios base: {len(changes)}. Cambios de módulo: {module_changes}."
                    ),
                    user_id=user_id,
                )
                db.commit()
            else:
                db.rollback()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError(
                "Ya existe un proceso con ese número de expediente para el tipo seleccionado."
            ) from exc

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message=(
                f"Se actualizó el proceso {process.numero_expediente}."
                if changes or module_changes
                else "No se detectaron cambios para guardar."
            ),
            process=detail,
        )

    def update_process_status(
        self,
        db: Session,
        process_id: int,
        payload: ProcessStatusUpdateRequest,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        estado = db.get(EstadoProceso, payload.estado_proceso_id)
        if estado is None:
            raise ValueError("El estado seleccionado no existe.")

        user_id = self._resolve_user_id(db, payload.usuario_id)
        previous_label = self._state_label(process.estado_proceso)
        next_label = self._state_label(estado)

        if process.estado_proceso_id != estado.id:
            process.estado_proceso_id = estado.id
            process.estado_proceso = estado
            self._record_process_history(
                db=db,
                process_id=process.id,
                field_name="estado_proceso",
                previous_value=previous_label,
                new_value=next_label,
                user_id=user_id,
            )
            self._record_process_event(
                db=db,
                process_id=process.id,
                action="evento.cambio_estado",
                summary=f"Estado actualizado de {previous_label or 'sin estado'} a {next_label}.",
                user_id=user_id,
            )

        if payload.observacion and payload.observacion.strip():
            module_table = self._resolve_module_mapping(process)[1] or "procesos"
            db.add(
                Observacion(
                    proceso_id=process.id,
                    modulo=module_table.upper(),
                    comentario=payload.observacion.strip(),
                    tipo="GESTION",
                    usuario_id=user_id,
                    importante=True,
                )
            )

        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message=f"Estado actualizado a {next_label}.",
            process=detail,
        )

    def add_process_observation(
        self,
        db: Session,
        process_id: int,
        payload: ProcessObservationCreateRequest,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        comentario = self._clean_text(payload.comentario)
        if not comentario:
            raise ValueError("Debes escribir el comentario de la actuación.")

        user_id = self._resolve_user_id(db, payload.usuario_id)
        module_table = self._resolve_module_mapping(process)[1] or "procesos"
        modulo = self._clean_text(payload.modulo) or module_table.upper()
        tipo = self._clean_text(payload.tipo) or "ACTUACION"

        observation = Observacion(
            proceso_id=process.id,
            modulo=modulo,
            comentario=comentario,
            tipo=tipo,
            usuario_id=user_id,
            importante=bool(payload.importante),
        )
        db.add(observation)
        db.flush()
        audit_log_service.log_event(
            db,
            table_name="observaciones",
            record_id=observation.id,
            action="evento.creacion",
            summary=f"Actuación manual registrada en {modulo}.",
            actor_user_id=user_id,
            previous_value=comentario,
        )
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.actuacion_manual",
            summary=f"Se registró una actuación manual tipo {tipo} en {modulo}.",
            user_id=user_id,
        )
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message="La actuación se registró correctamente.",
            process=detail,
        )

    def add_process_relation(
        self,
        db: Session,
        process_id: int,
        payload: ProcessRelationCreateRequest,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        related_process = self._get_process(db, payload.proceso_relacionado_id)
        if related_process is None:
            raise ValueError("El proceso relacionado no existe o no está disponible.")
        self._ensure_process_active(related_process)

        if related_process.id == process.id:
            raise ValueError("No puedes relacionar un proceso consigo mismo.")

        relation_type = self._normalize_relation_type(payload.tipo_relacion)
        if self._find_existing_relation(db, process.id, related_process.id, relation_type):
            raise ValueError("Ya existe una relación igual entre estos dos procesos.")

        user_id = self._resolve_user_id(db, payload.usuario_id)
        relation = ProcesoRelacion(
            proceso_id=process.id,
            proceso_relacionado_id=related_process.id,
            tipo_relacion=relation_type,
            observaciones=self._clean_text(payload.observaciones),
            usuario_id=user_id,
        )
        db.add(relation)
        db.flush()

        relation_label = RELATION_TYPE_OPTIONS.get(relation_type, relation_type.title())
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.relacion_manual",
            summary=f"Se relacionó con {related_process.numero_expediente} como {relation_label.lower()}.",
            user_id=user_id,
        )
        self._record_process_event(
            db=db,
            process_id=related_process.id,
            action="evento.relacion_manual",
            summary=f"Se relacionó con {process.numero_expediente} como {relation_label.lower()}.",
            user_id=user_id,
        )
        audit_log_service.log_event(
            db,
            table_name="proceso_relaciones",
            record_id=relation.id,
            action="evento.creacion",
            summary=(
                f"Relación manual {relation_type} entre "
                f"{process.numero_expediente} y {related_process.numero_expediente}. "
                f"{relation.observaciones or ''}"
            ).strip(),
            actor_user_id=user_id,
        )
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message=f"Se creó la relación con {related_process.numero_expediente}.",
            process=detail,
            related_process_id=related_process.id,
        )

    def update_process_relation(
        self,
        db: Session,
        process_id: int,
        relation_id: int,
        payload: ProcessRelationUpdateRequest,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        relation = self._get_process_relation(db, process_id, relation_id)
        if relation is None:
            raise ValueError("La relación seleccionada no existe.")

        related_process = self._get_process(db, payload.proceso_relacionado_id)
        if related_process is None:
            raise ValueError("El proceso relacionado no existe o no está disponible.")
        self._ensure_process_active(related_process)
        if related_process.id == process.id:
            raise ValueError("No puedes relacionar un proceso consigo mismo.")

        relation_type = self._normalize_relation_type(payload.tipo_relacion)
        existing = self._find_existing_relation(db, process.id, related_process.id, relation_type)
        if existing and existing.id != relation.id:
            raise ValueError("Ya existe una relación igual entre estos dos procesos.")

        previous_snapshot = self._relation_snapshot(relation, current_process_id=process.id)
        relation.proceso_id = process.id
        relation.proceso_relacionado_id = related_process.id
        relation.tipo_relacion = relation_type
        relation.observaciones = self._clean_text(payload.observaciones)
        relation.usuario_id = self._resolve_user_id(db, payload.usuario_id)
        db.flush()

        current_snapshot = self._relation_snapshot(relation, current_process_id=process.id)
        self._record_process_history(
            db=db,
            process_id=process.id,
            field_name="relacion_manual",
            previous_value=previous_snapshot,
            new_value=current_snapshot,
            user_id=relation.usuario_id,
            table_name="proceso_relaciones",
        )
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.relacion_actualizada",
            summary=f"Relación manual actualizada con {related_process.numero_expediente}.",
            user_id=relation.usuario_id,
            previous_value=previous_snapshot,
        )
        audit_log_service.log_event(
            db,
            table_name="proceso_relaciones",
            record_id=relation.id,
            action="evento.actualizacion",
            summary=f"Relación manual actualizada para {process.numero_expediente}: {current_snapshot}",
            actor_user_id=relation.usuario_id,
            previous_value=previous_snapshot,
        )
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message=f"Se actualizó la relación con {related_process.numero_expediente}.",
            process=detail,
            related_process_id=related_process.id,
        )

    def delete_process_relation(
        self,
        db: Session,
        process_id: int,
        relation_id: int,
        *,
        usuario_id: int | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        relation = self._get_process_relation(db, process_id, relation_id)
        if relation is None:
            raise ValueError("La relación seleccionada no existe.")

        current_user_id = self._resolve_user_id(db, usuario_id)
        snapshot = self._relation_snapshot(relation, current_process_id=process.id)
        related_process = relation.proceso_relacionado if relation.proceso_id == process.id else relation.proceso
        db.delete(relation)
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.relacion_eliminada",
            summary=f"Se eliminó la relación manual con {related_process.numero_expediente}.",
            user_id=current_user_id,
            previous_value=snapshot,
        )
        audit_log_service.log_event(
            db,
            table_name="proceso_relaciones",
            record_id=relation_id,
            action="evento.eliminacion",
            summary=f"Relación manual eliminada para {process.numero_expediente}.",
            actor_user_id=current_user_id,
            previous_value=snapshot,
        )
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message="La relación manual se eliminó correctamente.",
            process=detail,
            related_process_id=related_process.id,
        )

    def add_process_stage(
        self,
        db: Session,
        process_id: int,
        *,
        nombre_etapa: str,
        fecha_inicio: date | None,
        fecha_limite: date | None,
        estado: str | None,
        dias_duracion: int | None,
        observaciones: str | None,
        usuario_id: int | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        stage_name = self._clean_text(nombre_etapa)
        if not stage_name:
            raise ValueError("Debes indicar el nombre de la etapa.")

        if fecha_inicio and fecha_limite and fecha_limite < fecha_inicio:
            raise ValueError("La fecha límite no puede ser anterior a la fecha de inicio.")

        user_id = self._resolve_user_id(db, usuario_id)
        stage = EtapaProceso(
            proceso_id=process.id,
            nombre_etapa=stage_name,
            fecha_inicio=fecha_inicio,
            fecha_limite=fecha_limite,
            estado=self._clean_text(estado) or "PENDIENTE",
            dias_duracion=dias_duracion
            if dias_duracion is not None
            else self._calculate_stage_days(fecha_inicio, fecha_limite),
            observaciones=self._clean_text(observaciones),
        )
        db.add(stage)
        db.flush()

        self._record_process_history(
            db=db,
            process_id=process.id,
            field_name="etapa_creada",
            previous_value=None,
            new_value=f"{stage.nombre_etapa} | estado={stage.estado or 'PENDIENTE'}",
            user_id=user_id,
            table_name="etapas_proceso",
        )
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.etapa_creada",
            summary=f"Se creó la etapa {stage.nombre_etapa}.",
            user_id=user_id,
        )
        self._create_stage_observation(
            db=db,
            process=process,
            stage=stage,
            comentario=stage.observaciones,
            user_id=user_id,
        )
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message=f"Se creó la etapa {stage.nombre_etapa}.",
            process=detail,
        )

    def update_process_stage(
        self,
        db: Session,
        process_id: int,
        stage_id: int,
        *,
        nombre_etapa: str,
        fecha_inicio: date | None,
        fecha_limite: date | None,
        fecha_cierre: date | None,
        estado: str | None,
        dias_duracion: int | None,
        observaciones: str | None,
        usuario_id: int | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        stage = self._get_stage(db, process_id, stage_id)
        if stage is None:
            raise ValueError("La etapa indicada no existe para este proceso.")

        if fecha_inicio and fecha_limite and fecha_limite < fecha_inicio:
            raise ValueError("La fecha límite no puede ser anterior a la fecha de inicio.")
        if fecha_cierre and fecha_inicio and fecha_cierre < fecha_inicio:
            raise ValueError("La fecha de cierre no puede ser anterior a la fecha de inicio.")

        user_id = self._resolve_user_id(db, usuario_id)
        changes: list[tuple[str, str | None, str | None]] = []

        self._apply_stage_field_change(stage, "nombre_etapa", self._clean_text(nombre_etapa), changes)
        self._apply_stage_field_change(stage, "fecha_inicio", fecha_inicio, changes)
        self._apply_stage_field_change(stage, "fecha_limite", fecha_limite, changes)
        self._apply_stage_field_change(stage, "fecha_cierre", fecha_cierre, changes)
        self._apply_stage_field_change(stage, "estado", self._clean_text(estado), changes)
        next_days = (
            dias_duracion
            if dias_duracion is not None
            else self._calculate_stage_days(stage.fecha_inicio, stage.fecha_limite)
        )
        self._apply_stage_field_change(stage, "dias_duracion", next_days, changes)
        stage_note = self._clean_text(observaciones)
        self._apply_stage_field_change(stage, "observaciones", stage_note, changes)
        note_changed = any(field_name == "observaciones" for field_name, _, _ in changes)

        for field_name, previous, current in changes:
            self._record_process_history(
                db=db,
                process_id=process.id,
                field_name=f"{stage.nombre_etapa or 'etapa'}:{field_name}",
                previous_value=previous,
                new_value=current,
                user_id=user_id,
                table_name="etapas_proceso",
            )

        if note_changed:
            self._create_stage_observation(
                db=db,
                process=process,
                stage=stage,
                comentario=stage_note,
                user_id=user_id,
            )

        if changes:
            self._record_process_event(
                db=db,
                process_id=process.id,
                action="evento.etapa_actualizada",
                summary=f"Se actualizó la etapa {stage.nombre_etapa or stage.id}. Cambios: {len(changes)}.",
                user_id=user_id,
            )
            db.commit()
        else:
            db.rollback()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message="Etapa actualizada correctamente." if changes else "No se detectaron cambios en la etapa.",
            process=detail,
        )

    def close_process_stage(
        self,
        db: Session,
        process_id: int,
        stage_id: int,
        *,
        fecha_cierre: date | None,
        observacion: str | None,
        usuario_id: int | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        stage = self._get_stage(db, process_id, stage_id)
        if stage is None:
            raise ValueError("La etapa indicada no existe para este proceso.")

        user_id = self._resolve_user_id(db, usuario_id)
        close_date = fecha_cierre or date.today()
        previous_state = stage.estado
        previous_close = stage.fecha_cierre

        stage.fecha_cierre = close_date
        stage.estado = "CERRADA"
        if observacion and observacion.strip():
            stage.observaciones = observacion.strip()

        self._record_process_history(
            db=db,
            process_id=process.id,
            field_name=f"{stage.nombre_etapa or 'etapa'}:cierre",
            previous_value=self._stringify_value(previous_close) or self._stringify_value(previous_state),
            new_value=f"CERRADA | {close_date.isoformat()}",
            user_id=user_id,
            table_name="etapas_proceso",
        )
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.etapa_cerrada",
            summary=f"Se cerró la etapa {stage.nombre_etapa or stage.id} con fecha {close_date.isoformat()}.",
            user_id=user_id,
        )
        self._create_stage_observation(
            db=db,
            process=process,
            stage=stage,
            comentario=observacion.strip() if observacion and observacion.strip() else None,
            user_id=user_id,
        )
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso actualizado.")

        return ProcessActionResponse(
            message=f"La etapa {stage.nombre_etapa or stage.id} quedó cerrada.",
            process=detail,
        )

    def transition_hallazgo_to_indagacion(
        self,
        db: Session,
        process_id: int,
        *,
        numero_expediente: str,
        fecha_apertura: date | None,
        usuario_id: int | None,
        observacion: str | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        tipo_codigo = (process.tipo_proceso.codigo or "").strip().upper()
        if tipo_codigo != "HALLAZGO" or process.hallazgo is None:
            raise ValueError("Solo los procesos de Hallazgo se pueden pasar a Indagación.")

        numero_expediente = numero_expediente.strip()
        if not numero_expediente:
            raise ValueError("Debes indicar el número de expediente de la Indagación.")

        tipo_indagacion = self._resolve_indagacion_type(db)
        if tipo_indagacion is None:
            raise ValueError("No existe el tipo de proceso IP en la base de datos.")

        existing = db.scalar(
            select(Proceso).where(
                Proceso.tipo_proceso_id == tipo_indagacion.id,
                Proceso.numero_expediente == numero_expediente,
            )
        )
        if existing is not None:
            raise ValueError("Ya existe una Indagación Preliminar con ese número de expediente.")

        estado = self._resolve_default_estado(db)
        user_id = self._resolve_user_id(db, usuario_id)
        opening_date = fecha_apertura or date.today()
        related_number = process.hallazgo.numero_hallazgo or process.numero_expediente

        new_process = Proceso(
            tipo_proceso_id=tipo_indagacion.id,
            estado_proceso_id=estado.id if estado else None,
            numero_expediente=numero_expediente,
            numero_expediente_relacionado=related_number,
            entidad_afectada_id=process.entidad_afectada_id,
            fecha_hecho=process.fecha_hecho,
            fecha_inicio=opening_date,
            fecha_caducidad=process.fecha_caducidad,
            fecha_prescripcion=process.fecha_prescripcion,
            responsable_id=process.responsable_id,
            observaciones=observacion.strip() if observacion and observacion.strip() else None,
        )
        db.add(new_process)
        db.flush()

        db.add(
            IndagacionPreliminar(
                proceso_id=new_process.id,
                fecha_apertura_ip=opening_date,
                fecha_limite_decision_ip=self._add_months(opening_date, 6),
            )
        )

        if not process.hallazgo.apertura_ip:
            previous = "1" if process.hallazgo.apertura_ip else "0"
            process.hallazgo.apertura_ip = True
            self._record_module_change(
                db=db,
                table_name="hallazgos",
                process_id=process.id,
                field_name="apertura_ip",
                previous_value=previous,
                new_value="1",
                user_id=user_id,
            )

        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.transicion_salida",
            summary=f"El Hallazgo fue remitido a Indagación Preliminar {numero_expediente}.",
            user_id=user_id,
        )
        self._record_process_event(
            db=db,
            process_id=new_process.id,
            action="evento.transicion_entrada",
            summary=f"Creado desde Hallazgo {related_number}.",
            user_id=user_id,
        )
        db.add(
            Observacion(
                proceso_id=process.id,
                modulo="HALLAZGOS",
                comentario=f"El hallazgo fue remitido a Indagación Preliminar {numero_expediente}.",
                tipo="TRANSICION",
                usuario_id=user_id,
                importante=True,
            )
        )
        db.add(
            Observacion(
                proceso_id=new_process.id,
                modulo="INDAGACIONES_PRELIMINARES",
                comentario=(
                    observacion.strip()
                    if observacion and observacion.strip()
                    else f"Proceso creado desde Hallazgo {related_number}."
                ),
                tipo="TRANSICION",
                usuario_id=user_id,
                importante=True,
            )
        )

        db.commit()

        detail = self.get_process_detail(db, new_process.id)
        if detail is None:
            raise ValueError("No fue posible cargar la nueva Indagación creada.")

        return ProcessActionResponse(
            message=f"Se creó la Indagación Preliminar {numero_expediente}.",
            process=detail,
            related_process_id=new_process.id,
        )

    def transition_indagacion_to_prf(
        self,
        db: Session,
        process_id: int,
        *,
        destino: str,
        numero_expediente: str,
        fecha_apertura: date | None,
        usuario_id: int | None,
        observacion: str | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        if (process.tipo_proceso.codigo or "").strip().upper() != "IP" or process.indagacion_preliminar is None:
            raise ValueError("Solo las Indagaciones Preliminares se pueden pasar a PRF.")

        normalized_destino = (destino or "").strip().upper()
        if normalized_destino in {"ORDINARIO", "PRF_ORDINARIO"}:
            target_code = "PRF_ORDINARIO"
            target_label = "PRF Ordinario"
        elif normalized_destino in {"VERBAL", "PRF_VERBAL"}:
            target_code = "PRF_VERBAL"
            target_label = "PRF Verbal"
        else:
            raise ValueError("Debes seleccionar si la transición va a PRF Ordinario o PRF Verbal.")

        target_type = self._resolve_type(db, target_code)
        if target_type is None:
            raise ValueError(f"No existe el tipo de proceso {target_label} en la base de datos.")

        numero_expediente = (numero_expediente or "").strip()
        if not numero_expediente:
            raise ValueError("Debes indicar el número de expediente del PRF.")

        self._ensure_unique_process_number(db, target_type.id, numero_expediente)

        user_id = self._resolve_user_id(db, usuario_id)
        opening_date = fecha_apertura or date.today()
        new_process = self._build_transition_process(
            db=db,
            source_process=process,
            target_type=target_type,
            numero_expediente=numero_expediente,
            fecha_inicio=opening_date,
            observacion=observacion,
        )
        db.add(new_process)
        db.flush()

        if target_code == "PRF_ORDINARIO":
            db.add(
                PrfOrdinario(
                    proceso_id=new_process.id,
                    numero_indagacion_preliminar=process.numero_expediente,
                    fecha_auto_apertura=opening_date,
                )
            )
        else:
            db.add(
                PrfVerbal(
                    proceso_id=new_process.id,
                    fecha_auto_apertura=opening_date,
                )
            )

        self._record_process_history(
            db=db,
            process_id=new_process.id,
            field_name="creacion",
            previous_value=None,
            new_value=f"Creado desde Indagación {process.numero_expediente}.",
            user_id=user_id,
            table_name="procesos",
        )
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.transicion_salida",
            summary=f"La Indagación fue remitida a {target_label} {numero_expediente}.",
            user_id=user_id,
        )
        self._record_process_event(
            db=db,
            process_id=new_process.id,
            action="evento.transicion_entrada",
            summary=f"Creado desde Indagación {process.numero_expediente}.",
            user_id=user_id,
        )
        self._add_transition_observations(
            db=db,
            source_process=process,
            source_module="INDAGACIONES_PRELIMINARES",
            source_message=f"La indagación fue remitida a {target_label} {numero_expediente}.",
            target_process_id=new_process.id,
            target_module=TYPE_RELATION_MAP[target_code][1].upper(),
            target_message=(
                observacion.strip()
                if observacion and observacion.strip()
                else f"Proceso creado desde Indagación {process.numero_expediente}."
            ),
            user_id=user_id,
        )
        db.commit()

        detail = self.get_process_detail(db, new_process.id)
        if detail is None:
            raise ValueError("No fue posible cargar el nuevo PRF creado.")

        return ProcessActionResponse(
            message=f"Se creó el {target_label} {numero_expediente}.",
            process=detail,
            related_process_id=new_process.id,
        )

    def transition_prf_to_cobro(
        self,
        db: Session,
        process_id: int,
        *,
        numero_expediente: str,
        fecha_apertura: date | None,
        usuario_id: int | None,
        observacion: str | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id)
        if process is None:
            return None
        self._ensure_process_active(process)

        tipo_codigo = (process.tipo_proceso.codigo or "").strip().upper()
        if tipo_codigo not in {"PRF_ORDINARIO", "PRF_VERBAL"}:
            raise ValueError("Solo los PRF se pueden pasar a Cobro Coactivo.")

        target_type = self._resolve_type(db, "COBRO_COACTIVO")
        if target_type is None:
            raise ValueError("No existe el tipo de proceso Cobro Coactivo en la base de datos.")

        numero_expediente = (numero_expediente or "").strip()
        if not numero_expediente:
            raise ValueError("Debes indicar el número de expediente del Cobro Coactivo.")

        self._ensure_unique_process_number(db, target_type.id, numero_expediente)

        user_id = self._resolve_user_id(db, usuario_id)
        opening_date = fecha_apertura or date.today()
        new_process = self._build_transition_process(
            db=db,
            source_process=process,
            target_type=target_type,
            numero_expediente=numero_expediente,
            fecha_inicio=opening_date,
            observacion=observacion,
        )
        db.add(new_process)
        db.flush()

        db.add(
            CobroCoactivo(
                proceso_id=new_process.id,
                numero_proceso=numero_expediente,
                fecha_mandamiento_pago=opening_date,
                estado=self._state_label(self._resolve_default_estado(db)),
            )
        )

        if process.prf_ordinario is not None and not process.prf_ordinario.traslado_coactiva:
            process.prf_ordinario.traslado_coactiva = True
            self._record_module_change(
                db=db,
                table_name="prf_ordinarios",
                process_id=process.id,
                field_name="traslado_coactiva",
                previous_value="0",
                new_value="1",
                user_id=user_id,
            )

        source_label = "PRF Ordinario" if tipo_codigo == "PRF_ORDINARIO" else "PRF Verbal"
        self._record_process_history(
            db=db,
            process_id=new_process.id,
            field_name="creacion",
            previous_value=None,
            new_value=f"Creado desde {source_label} {process.numero_expediente}.",
            user_id=user_id,
            table_name="procesos",
        )
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.transicion_salida",
            summary=f"El {source_label} fue remitido a Cobro Coactivo {numero_expediente}.",
            user_id=user_id,
        )
        self._record_process_event(
            db=db,
            process_id=new_process.id,
            action="evento.transicion_entrada",
            summary=f"Creado desde {source_label} {process.numero_expediente}.",
            user_id=user_id,
        )
        self._add_transition_observations(
            db=db,
            source_process=process,
            source_module=TYPE_RELATION_MAP[tipo_codigo][1].upper(),
            source_message=f"El proceso fue remitido a Cobro Coactivo {numero_expediente}.",
            target_process_id=new_process.id,
            target_module="COBROS_COACTIVOS",
            target_message=(
                observacion.strip()
                if observacion and observacion.strip()
                else f"Proceso creado desde {source_label} {process.numero_expediente}."
            ),
            user_id=user_id,
        )
        db.commit()

        detail = self.get_process_detail(db, new_process.id)
        if detail is None:
            raise ValueError("No fue posible cargar el nuevo Cobro Coactivo creado.")

        return ProcessActionResponse(
            message=f"Se creó el Cobro Coactivo {numero_expediente}.",
            process=detail,
            related_process_id=new_process.id,
        )

    def build_report_rows(
        self,
        db: Session,
        *,
        q: str | None = None,
        tipo_proceso: str | None = None,
        estado_proceso_id: int | None = None,
        responsable_id: int | None = None,
        entidad_id: int | None = None,
        fecha_campo: str | None = None,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
        scope: str | None = None,
    ) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for process in self._filter_processes(
            db,
            q=q,
            tipo_proceso=tipo_proceso,
            estado_proceso_id=estado_proceso_id,
            responsable_id=responsable_id,
            entidad_id=entidad_id,
            fecha_campo=fecha_campo,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            scope=scope,
        ):
            _, module_table = self._resolve_module_mapping(process)
            rows.append(
                {
                    "id": str(process.id),
                    "expediente": process.numero_expediente or "",
                    "relacionado": process.numero_expediente_relacionado or "",
                    "tipo_proceso": process.tipo_proceso.nombre or "",
                    "codigo_tipo": process.tipo_proceso.codigo or "",
                    "estado": self._state_label(process.estado_proceso) or "",
                    "entidad_afectada": process.entidad_afectada.nombre if process.entidad_afectada else "",
                    "nit_entidad": process.entidad_afectada.nit if process.entidad_afectada else "",
                    "responsable": process.responsable.nombre if process.responsable else "",
                    "responsable_email": process.responsable.email if process.responsable else "",
                    "modulo_actual": module_table or "",
                    "referencia_modulo": self._module_reference(process),
                    "fecha_hecho": self._stringify_value(process.fecha_hecho) or "",
                    "fecha_inicio": self._stringify_value(process.fecha_inicio) or "",
                    "fecha_caducidad": self._stringify_value(process.fecha_caducidad) or "",
                    "fecha_prescripcion": self._stringify_value(process.fecha_prescripcion) or "",
                    "ultima_actualizacion": self._stringify_value(process.updated_at) or "",
                }
            )
        return rows

    def build_report_filters_summary(
        self,
        db: Session,
        *,
        q: str | None = None,
        tipo_proceso: str | None = None,
        estado_proceso_id: int | None = None,
        responsable_id: int | None = None,
        entidad_id: int | None = None,
        fecha_campo: str | None = None,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
        scope: str | None = None,
    ) -> list[tuple[str, str]]:
        filters: list[tuple[str, str]] = []
        if q:
            filters.append(("Búsqueda", q.strip()))
        if tipo_proceso:
            tipo = db.scalar(select(TipoProceso).where(TipoProceso.codigo == tipo_proceso.strip().upper()))
            filters.append(("Módulo", tipo.nombre if tipo else tipo_proceso.strip()))
        if estado_proceso_id:
            estado = db.get(EstadoProceso, estado_proceso_id)
            filters.append(("Estado", estado.nombre if estado else str(estado_proceso_id)))
        if responsable_id:
            responsable = db.get(Usuario, responsable_id)
            filters.append(("Responsable", responsable.nombre if responsable else str(responsable_id)))
        if entidad_id:
            entidad = db.get(EntidadAfectada, entidad_id)
            filters.append(("Entidad", entidad.nombre if entidad else str(entidad_id)))
        if fecha_campo:
            filters.append(("Campo de fecha", REPORT_DATE_FIELD_LABELS.get(fecha_campo, fecha_campo)))
        if fecha_desde:
            filters.append(("Fecha desde", self._stringify_value(fecha_desde) or ""))
        if fecha_hasta:
            filters.append(("Fecha hasta", self._stringify_value(fecha_hasta) or ""))
        if scope:
            filters.append(("Corte rápido", scope.strip()))
        if not filters:
            filters.append(("Filtros", "Todos los procesos activos según el corte seleccionado"))
        return filters

    def delete_process(
        self,
        db: Session,
        process_id: int,
        *,
        usuario_id: int | None,
    ) -> ProcessDeleteResponse | None:
        process = self._get_process(db, process_id, include_deleted=True)
        if process is None:
            return None

        user_id = self._resolve_user_id(db, usuario_id)
        process_label = process.numero_expediente
        if process.eliminado:
            return ProcessDeleteResponse(
                message=f"El proceso {process_label} ya estaba en papelera.",
                deleted_process_id=process_id,
            )

        process.eliminado = True
        process.eliminado_at = datetime.now()
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.eliminacion_logica",
            summary="Proceso enviado a papelera por administrador.",
            user_id=user_id,
            previous_value=process_label,
        )
        canceled_count = 0
        notifications = db.scalars(
            select(NotificacionEmail).where(
                NotificacionEmail.proceso_id == process.id,
                NotificacionEmail.estado.in_(["PENDIENTE", "ERROR"]),
            )
        ).all()
        for notification in notifications:
            notification.estado = "CANCELADA"
            notification.error_envio = "Notificación cancelada porque el proceso fue enviado a papelera."
            canceled_count += 1
        db.commit()

        return ProcessDeleteResponse(
            message=(
                f"El proceso {process_label} fue enviado a papelera. "
                f"Notificaciones canceladas: {canceled_count}."
            ),
            deleted_process_id=process_id,
        )

    def restore_process(
        self,
        db: Session,
        process_id: int,
        *,
        usuario_id: int | None,
    ) -> ProcessActionResponse | None:
        process = self._get_process(db, process_id, include_deleted=True)
        if process is None:
            return None

        if not process.eliminado:
            detail = self.get_process_detail(db, process.id)
            if detail is None:
                raise ValueError("No fue posible recargar el proceso.")
            return ProcessActionResponse(
                message=f"El proceso {process.numero_expediente} ya estaba activo.",
                process=detail,
            )

        user_id = self._resolve_user_id(db, usuario_id)
        process.eliminado = False
        process.eliminado_at = None
        self._record_process_event(
            db=db,
            process_id=process.id,
            action="evento.restauracion",
            summary="Proceso restaurado desde papelera.",
            user_id=user_id,
            previous_value="Proceso en papelera",
        )
        restored_count = 0
        notifications = db.scalars(
            select(NotificacionEmail).where(
                NotificacionEmail.proceso_id == process.id,
                NotificacionEmail.estado == "CANCELADA",
            )
        ).all()
        for notification in notifications:
            if notification.fecha_envio is None:
                notification.estado = "PENDIENTE"
                notification.error_envio = None
                restored_count += 1
        db.commit()

        detail = self.get_process_detail(db, process.id)
        if detail is None:
            raise ValueError("No fue posible recargar el proceso restaurado.")

        return ProcessActionResponse(
            message=(
                f"El proceso {process.numero_expediente} fue restaurado. "
                f"Notificaciones reactivadas: {restored_count}."
            ),
            process=detail,
        )

    def _query_processes(self, db: Session) -> list[Proceso]:
        return db.scalars(
            select(Proceso).options(
                selectinload(Proceso.tipo_proceso),
                selectinload(Proceso.estado_proceso),
                selectinload(Proceso.entidad_afectada),
                selectinload(Proceso.responsable),
                selectinload(Proceso.hallazgo),
                selectinload(Proceso.indagacion_preliminar),
                selectinload(Proceso.prf_ordinario),
                selectinload(Proceso.prf_verbal),
                selectinload(Proceso.cobro_coactivo),
                selectinload(Proceso.pasf),
                selectinload(Proceso.etapas),
            )
        ).all()

    def _get_process(self, db: Session, process_id: int, *, include_deleted: bool = True) -> Proceso | None:
        query = (
            select(Proceso)
            .where(Proceso.id == process_id)
            .options(
                selectinload(Proceso.tipo_proceso),
                selectinload(Proceso.estado_proceso),
                selectinload(Proceso.entidad_afectada),
                selectinload(Proceso.responsable),
                selectinload(Proceso.hallazgo),
                selectinload(Proceso.indagacion_preliminar),
                selectinload(Proceso.prf_ordinario),
                selectinload(Proceso.prf_verbal),
                selectinload(Proceso.cobro_coactivo),
                selectinload(Proceso.pasf),
                selectinload(Proceso.etapas),
            )
        )
        if not include_deleted:
            query = query.where(Proceso.eliminado.is_(False))
        return db.scalar(query)

    def _get_process_relation(
        self,
        db: Session,
        process_id: int,
        relation_id: int,
    ) -> ProcesoRelacion | None:
        return db.scalar(
            select(ProcesoRelacion)
            .where(
                ProcesoRelacion.id == relation_id,
                or_(
                    ProcesoRelacion.proceso_id == process_id,
                    ProcesoRelacion.proceso_relacionado_id == process_id,
                ),
            )
            .options(
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.tipo_proceso),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.estado_proceso),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.entidad_afectada),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.responsable),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.hallazgo),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.indagacion_preliminar),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.prf_ordinario),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.prf_verbal),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.cobro_coactivo),
                selectinload(ProcesoRelacion.proceso)
                .selectinload(Proceso.pasf),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.tipo_proceso),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.estado_proceso),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.entidad_afectada),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.responsable),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.hallazgo),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.indagacion_preliminar),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.prf_ordinario),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.prf_verbal),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.cobro_coactivo),
                selectinload(ProcesoRelacion.proceso_relacionado)
                .selectinload(Proceso.pasf),
            )
        )

    def _list_related_processes(self, db: Session, process: Proceso) -> list[Proceso]:
        identifiers = {
            value
            for value in {
                process.numero_expediente,
                process.numero_expediente_relacionado,
                process.hallazgo.numero_hallazgo if process.hallazgo else None,
            }
            if value
        }
        if not identifiers:
            return []

        related = db.scalars(
            select(Proceso)
            .where(
                Proceso.id != process.id,
                Proceso.eliminado.is_(False),
                or_(
                    Proceso.numero_expediente_relacionado.in_(identifiers),
                    Proceso.numero_expediente.in_(identifiers),
                ),
            )
            .options(
                selectinload(Proceso.tipo_proceso),
                selectinload(Proceso.estado_proceso),
                selectinload(Proceso.entidad_afectada),
                selectinload(Proceso.responsable),
                selectinload(Proceso.hallazgo),
                selectinload(Proceso.indagacion_preliminar),
                selectinload(Proceso.prf_ordinario),
                selectinload(Proceso.prf_verbal),
                selectinload(Proceso.cobro_coactivo),
                selectinload(Proceso.pasf),
            )
        ).all()
        related.sort(key=lambda item: (item.updated_at or datetime.min, item.id), reverse=True)
        return related

    def _list_manual_relations(self, db: Session, process: Proceso) -> list[ProcessRelationItem]:
        try:
            relations = db.scalars(
                select(ProcesoRelacion)
                .where(
                    or_(
                        ProcesoRelacion.proceso_id == process.id,
                        ProcesoRelacion.proceso_relacionado_id == process.id,
                    )
                )
                .options(
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.tipo_proceso),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.estado_proceso),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.entidad_afectada),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.responsable),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.hallazgo),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.indagacion_preliminar),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.prf_ordinario),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.prf_verbal),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.cobro_coactivo),
                    selectinload(ProcesoRelacion.proceso)
                    .selectinload(Proceso.pasf),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.tipo_proceso),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.estado_proceso),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.entidad_afectada),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.responsable),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.hallazgo),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.indagacion_preliminar),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.prf_ordinario),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.prf_verbal),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.cobro_coactivo),
                    selectinload(ProcesoRelacion.proceso_relacionado)
                    .selectinload(Proceso.pasf),
                )
                .order_by(ProcesoRelacion.updated_at.desc(), ProcesoRelacion.id.desc())
            ).all()
        except SQLAlchemyError:
            return []
        return [self._to_relation_item(process, relation) for relation in relations]

    def _get_stage(self, db: Session, process_id: int, stage_id: int) -> EtapaProceso | None:
        return db.scalar(
            select(EtapaProceso).where(
                EtapaProceso.id == stage_id,
                EtapaProceso.proceso_id == process_id,
            )
        )

    def _matches_scope(self, process: Proceso, scope: str) -> bool:
        normalized = (scope or "").strip().lower()
        if normalized in {"papelera", "eliminados", "eliminado", "trash"}:
            return bool(process.eliminado)
        if normalized in {"archivados", "archivado", "cerrados"}:
            return self._is_archived_process(process)
        if normalized in {"vencidos", "vencido"}:
            return self._is_process_overdue(process)
        if normalized in {"proximos", "proximo", "próximos", "próximo"}:
            return self._is_process_due_soon(process)
        return True

    def _is_archived_process(self, process: Proceso) -> bool:
        code = (process.estado_proceso.codigo if process.estado_proceso else "") or ""
        name = (process.estado_proceso.nombre if process.estado_proceso else "") or ""
        normalized_code = code.strip().upper()
        normalized_name = name.strip().upper()
        return (
            normalized_code in ARCHIVED_STATUS_CODES
            or "ARCHIV" in normalized_name
            or "CERR" in normalized_name
            or "FINALIZ" in normalized_name
        )

    def _is_process_overdue(self, process: Proceso) -> bool:
        if self._is_archived_process(process):
            return False

        today = date.today()
        critical_dates = [process.fecha_caducidad, process.fecha_prescripcion]
        if any(item is not None and item < today for item in critical_dates):
            return True

        return any(
            stage.fecha_limite is not None
            and stage.fecha_limite < today
            and not stage.fecha_cierre
            and (stage.estado or "").strip().upper() != "CERRADA"
            for stage in process.etapas
        )

    def _is_process_due_soon(self, process: Proceso, *, days: int = 30) -> bool:
        if self._is_archived_process(process):
            return False

        today = date.today()
        end_date = today.fromordinal(today.toordinal() + days)
        critical_dates = [process.fecha_caducidad, process.fecha_prescripcion]
        if any(item is not None and today <= item <= end_date for item in critical_dates):
            return True

        return any(
            stage.fecha_limite is not None
            and today <= stage.fecha_limite <= end_date
            and not stage.fecha_cierre
            and (stage.estado or "").strip().upper() != "CERRADA"
            for stage in process.etapas
        )

    def _process_search_text(self, process: Proceso) -> str:
        chunks = [
            process.numero_expediente,
            process.numero_expediente_relacionado,
            process.tipo_proceso.nombre if process.tipo_proceso else None,
            process.tipo_proceso.codigo if process.tipo_proceso else None,
            process.entidad_afectada.nombre if process.entidad_afectada else None,
            process.responsable.nombre if process.responsable else None,
            self._module_reference(process),
        ]
        return " ".join(item.lower() for item in chunks if item)

    def _module_reference(self, process: Proceso) -> str | None:
        if process.hallazgo and process.hallazgo.numero_hallazgo:
            return process.hallazgo.numero_hallazgo
        if process.prf_ordinario and process.prf_ordinario.numero_indagacion_preliminar:
            return process.prf_ordinario.numero_indagacion_preliminar
        if process.cobro_coactivo and process.cobro_coactivo.numero_proceso:
            return process.cobro_coactivo.numero_proceso
        return process.numero_expediente_relacionado

    def _to_relation_item(self, current_process: Proceso, relation: ProcesoRelacion) -> ProcessRelationItem:
        is_outgoing = relation.proceso_id == current_process.id
        related_process = relation.proceso_relacionado if is_outgoing else relation.proceso
        return ProcessRelationItem(
            id=relation.id,
            tipo_relacion=relation.tipo_relacion,
            tipo_relacion_nombre=RELATION_TYPE_OPTIONS.get(
                relation.tipo_relacion,
                relation.tipo_relacion.replace("_", " ").title(),
            ),
            direccion="SALIENTE" if is_outgoing else "ENTRANTE",
            observaciones=relation.observaciones,
            usuario_id=relation.usuario_id,
            created_at=relation.created_at,
            updated_at=relation.updated_at,
            proceso_relacionado=self._to_process_list_item(related_process),
        )

    @staticmethod
    def _normalize_relation_type(raw_value: str | None) -> str:
        normalized = (raw_value or "").strip().upper().replace(" ", "_")
        if not normalized:
            raise ValueError("Debes seleccionar el tipo de relación.")
        if normalized not in RELATION_TYPE_OPTIONS:
            raise ValueError("El tipo de relación seleccionado no es válido.")
        return normalized

    def _find_existing_relation(
        self,
        db: Session,
        process_id: int,
        related_process_id: int,
        relation_type: str,
    ) -> ProcesoRelacion | None:
        return db.scalar(
            select(ProcesoRelacion).where(
                ProcesoRelacion.tipo_relacion == relation_type,
                or_(
                    (ProcesoRelacion.proceso_id == process_id)
                    & (ProcesoRelacion.proceso_relacionado_id == related_process_id),
                    (ProcesoRelacion.proceso_id == related_process_id)
                    & (ProcesoRelacion.proceso_relacionado_id == process_id),
                ),
            )
        )

    def _relation_snapshot(self, relation: ProcesoRelacion, *, current_process_id: int) -> str:
        other_process = (
            relation.proceso_relacionado
            if relation.proceso_id == current_process_id
            else relation.proceso
        )
        relation_label = RELATION_TYPE_OPTIONS.get(relation.tipo_relacion, relation.tipo_relacion)
        notes = self._clean_text(relation.observaciones) or "Sin observaciones"
        return f"{relation_label} | {other_process.numero_expediente} | {notes}"

    def _filter_processes(
        self,
        db: Session,
        *,
        q: str | None = None,
        tipo_proceso: str | None = None,
        estado_proceso_id: int | None = None,
        responsable_id: int | None = None,
        entidad_id: int | None = None,
        fecha_campo: str | None = None,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
        scope: str | None = None,
    ) -> list[Proceso]:
        processes = self._query_processes(db)
        query_text = (q or "").strip().lower()
        normalized_tipo = (tipo_proceso or "").strip().upper()
        normalized_scope = (scope or "").strip().lower()
        normalized_date_field = (fecha_campo or "").strip()
        show_deleted_only = normalized_scope in {"papelera", "eliminados", "eliminado", "trash"}

        processes = [process for process in processes if bool(process.eliminado) == show_deleted_only]

        if query_text:
            processes = [
                process
                for process in processes
                if query_text in self._process_search_text(process)
            ]

        if normalized_tipo:
            processes = [
                process
                for process in processes
                if (process.tipo_proceso.codigo or "").strip().upper() == normalized_tipo
            ]

        if estado_proceso_id:
            processes = [process for process in processes if process.estado_proceso_id == estado_proceso_id]

        if responsable_id:
            processes = [process for process in processes if process.responsable_id == responsable_id]

        if entidad_id:
            processes = [process for process in processes if process.entidad_afectada_id == entidad_id]

        if normalized_date_field:
            processes = [
                process
                for process in processes
                if self._matches_date_filter(
                    process,
                    field_name=normalized_date_field,
                    start_date=fecha_desde,
                    end_date=fecha_hasta,
                )
            ]

        if normalized_scope and normalized_scope not in {"todos", "all", "papelera", "eliminados", "eliminado", "trash"}:
            processes = [
                process
                for process in processes
                if self._matches_scope(process, normalized_scope)
            ]

        processes.sort(key=lambda item: (item.updated_at or datetime.min, item.id), reverse=True)
        return processes

    def _matches_date_filter(
        self,
        process: Proceso,
        *,
        field_name: str,
        start_date: date | None,
        end_date: date | None,
    ) -> bool:
        if field_name not in REPORT_DATE_FIELD_LABELS:
            return True

        raw_value = getattr(process, field_name, None)
        if raw_value is None:
            return False

        value = raw_value.date() if isinstance(raw_value, datetime) else raw_value
        if start_date and value < start_date:
            return False
        if end_date and value > end_date:
            return False
        return True

    def _resolve_module_mapping(self, process: Proceso) -> tuple[str | None, str | None]:
        tipo_codigo = (process.tipo_proceso.codigo or "").strip().upper()
        mapping = TYPE_RELATION_MAP.get(tipo_codigo)
        if mapping is not None:
            return mapping

        for relation_name, table_name in TYPE_RELATION_MAP.values():
            if getattr(process, relation_name, None) is not None:
                return relation_name, table_name
        return None, None

    def _serialize_detail(self, detail: Any | None) -> dict[str, Any]:
        if detail is None:
            return {}

        payload: dict[str, Any] = {}
        for column in detail.__table__.columns:
            if column.name == "proceso_id":
                continue
            payload[column.name] = getattr(detail, column.name)
        return payload

    def _to_process_list_item(self, process: Proceso) -> ProcessListItem:
        _, module_table = self._resolve_module_mapping(process)
        return ProcessListItem(
            id=process.id,
            numero_expediente=process.numero_expediente,
            numero_expediente_relacionado=process.numero_expediente_relacionado,
            tipo_proceso_codigo=process.tipo_proceso.codigo,
            tipo_proceso_nombre=process.tipo_proceso.nombre,
            estado_proceso_id=process.estado_proceso_id,
            estado_proceso_codigo=process.estado_proceso.codigo if process.estado_proceso else None,
            estado_proceso_nombre=process.estado_proceso.nombre if process.estado_proceso else None,
            entidad_afectada=process.entidad_afectada.nombre if process.entidad_afectada else None,
            fecha_hecho=process.fecha_hecho,
            fecha_inicio=process.fecha_inicio,
            fecha_caducidad=process.fecha_caducidad,
            fecha_prescripcion=process.fecha_prescripcion,
            responsable_id=process.responsable_id,
            responsable_nombre=process.responsable.nombre if process.responsable else None,
            observaciones=process.observaciones,
            eliminado=bool(process.eliminado),
            eliminado_at=process.eliminado_at,
            updated_at=process.updated_at,
            current_module_table=module_table,
        )

    @staticmethod
    def _ensure_process_active(process: Proceso) -> None:
        if process.eliminado:
            raise ValueError("Este proceso está en papelera. Debes restaurarlo antes de modificarlo.")

    @staticmethod
    def _resolve_user_id(db: Session, user_id: int | None) -> int | None:
        if not user_id:
            return None
        return db.scalar(select(Usuario.id).where(Usuario.id == user_id))

    @staticmethod
    def _state_label(state: EstadoProceso | None) -> str | None:
        if state is None:
            return None
        return state.nombre or state.codigo

    def _resolve_state(self, db: Session, state_id: int | None) -> EstadoProceso | None:
        if state_id is None:
            return self._resolve_default_estado(db)
        estado = db.get(EstadoProceso, state_id)
        if estado is None:
            raise ValueError("El estado seleccionado no existe.")
        return estado

    def _resolve_entity(
        self,
        db: Session,
        name: str | None,
        nit: str | None = None,
    ) -> EntidadAfectada | None:
        cleaned_name = self._clean_text(name)
        cleaned_nit = self._clean_text(nit)

        if not cleaned_name and not cleaned_nit:
            return None

        if cleaned_nit:
            entity = db.scalar(select(EntidadAfectada).where(EntidadAfectada.nit == cleaned_nit))
            if entity is not None:
                if entity.activa is False:
                    entity.activa = True
                    entity.eliminado_at = None
                if cleaned_name and entity.nombre != cleaned_name:
                    duplicated_name = db.scalar(
                        select(EntidadAfectada).where(
                            func.lower(EntidadAfectada.nombre) == cleaned_name.lower(),
                            EntidadAfectada.id != entity.id,
                        )
                    )
                    if duplicated_name is None:
                        entity.nombre = cleaned_name
                return entity

        if cleaned_name:
            entity = db.scalar(select(EntidadAfectada).where(EntidadAfectada.nombre == cleaned_name))
            if entity is not None:
                if entity.activa is False:
                    entity.activa = True
                    entity.eliminado_at = None
                if cleaned_nit and entity.nit != cleaned_nit:
                    entity.nit = cleaned_nit
                return entity

        if cleaned_nit and not cleaned_name:
            raise ValueError("Si vas a crear una entidad nueva con NIT, también debes escribir el nombre.")

        entity = EntidadAfectada(nombre=cleaned_name, nit=cleaned_nit, activa=True, eliminado_at=None)
        db.add(entity)
        db.flush()
        return entity

    def _ensure_module_detail(self, process: Proceso) -> None:
        relation_name, table_name = self._resolve_module_mapping(process)
        if relation_name and getattr(process, relation_name, None) is not None:
            return

        tipo_codigo = (process.tipo_proceso.codigo or "").strip().upper()
        mapping = TYPE_RELATION_MAP.get(tipo_codigo)
        if mapping is None:
            return

        relation_name, table_name = mapping
        model = MODULE_MODEL_MAP.get(table_name)
        if model is None:
            return

        payload: dict[str, Any] = {"proceso_id": process.id}
        if table_name == "hallazgos":
            payload["numero_hallazgo"] = process.numero_expediente
        elif table_name == "indagaciones_preliminares" and process.fecha_inicio:
            payload["fecha_apertura_ip"] = process.fecha_inicio
            payload["fecha_limite_decision_ip"] = self._add_months(process.fecha_inicio, 6)

        detail = model(**payload)
        setattr(process, relation_name, detail)

    def _apply_module_detail(
        self,
        *,
        db: Session,
        process: Proceso,
        payload: dict[str, Any] | None,
        user_id: int | None,
        create_mode: bool,
    ) -> int:
        if not payload:
            return 0

        relation_name, table_name = self._resolve_module_mapping(process)
        if relation_name is None or table_name is None:
            return 0

        detail = getattr(process, relation_name, None)
        if detail is None:
            self._ensure_module_detail(process)
            detail = getattr(process, relation_name, None)
        if detail is None:
            return 0

        changed_count = 0

        for column in detail.__table__.columns:
            if column.name == "proceso_id" or column.name not in payload:
                continue

            new_value = self._coerce_module_value(column, payload.get(column.name))
            current_value = getattr(detail, column.name)
            if current_value == new_value:
                continue

            setattr(detail, column.name, new_value)
            changed_count += 1
            if user_id is not None:
                self._record_module_change(
                    db=db,
                    table_name=table_name,
                    process_id=process.id,
                    field_name=column.name,
                    previous_value=None if create_mode else self._stringify_value(current_value),
                    new_value=self._stringify_value(new_value),
                    user_id=user_id,
                )

        return changed_count

    def _record_module_change(
        self,
        *,
        db: Session,
        table_name: str,
        process_id: int,
        field_name: str,
        previous_value: str | None,
        new_value: str | None,
        user_id: int | None,
    ) -> None:
        audit_log_service.log_event(
            db,
            table_name=table_name,
            record_id=process_id,
            action=field_name,
            summary=new_value,
            actor_user_id=user_id,
            previous_value=previous_value,
        )

    def _record_process_history(
        self,
        *,
        db: Session,
        process_id: int,
        field_name: str,
        previous_value: str | None,
        new_value: str | None,
        user_id: int | None,
        table_name: str = "procesos",
    ) -> None:
        audit_log_service.log_event(
            db,
            table_name=table_name,
            record_id=process_id,
            action=field_name,
            summary=new_value,
            actor_user_id=user_id,
            previous_value=previous_value,
        )

    def _record_process_event(
        self,
        *,
        db: Session,
        process_id: int,
        action: str,
        summary: str,
        user_id: int | None,
        previous_value: str | None = None,
    ) -> None:
        audit_log_service.log_event(
            db,
            table_name="procesos",
            record_id=process_id,
            action=action,
            summary=summary,
            actor_user_id=user_id,
            previous_value=previous_value,
        )

    def _create_stage_observation(
        self,
        *,
        db: Session,
        process: Proceso,
        stage: EtapaProceso,
        comentario: str | None,
        user_id: int | None,
    ) -> None:
        note = self._clean_text(comentario)
        if not note:
            return

        module_table = self._resolve_module_mapping(process)[1] or "procesos"
        db.add(
            Observacion(
                proceso_id=process.id,
                etapa_proceso_id=stage.id,
                modulo=module_table.upper(),
                comentario=note,
                tipo="ETAPA",
                usuario_id=user_id,
                importante=False,
            )
        )

    @staticmethod
    def _clean_text(value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    def _apply_stage_field_change(
        self,
        stage: EtapaProceso,
        field_name: str,
        new_value: Any,
        changes: list[tuple[str, str | None, str | None]],
    ) -> None:
        current_value = getattr(stage, field_name)
        if current_value == new_value:
            return
        changes.append((field_name, self._stringify_value(current_value), self._stringify_value(new_value)))
        setattr(stage, field_name, new_value)

    def _coerce_module_value(self, column, value: Any) -> Any:
        if value in (None, ""):
            return None

        try:
            python_type = column.type.python_type
        except NotImplementedError:
            python_type = str

        if python_type is bool:
            if isinstance(value, bool):
                return value
            normalized = str(value).strip().lower()
            return normalized in {"1", "true", "si", "sí", "yes", "on"}

        if python_type is date:
            if isinstance(value, date):
                return value
            if isinstance(value, datetime):
                return value.date()
            return date.fromisoformat(str(value))

        if python_type is Decimal:
            if isinstance(value, Decimal):
                return value
            return Decimal(str(value))

        if python_type is int:
            return int(value)

        return self._clean_text(str(value))

    def _apply_field_change(
        self,
        target: Proceso,
        field_name: str,
        new_value: Any,
        changes: list[tuple[str, str | None, str | None]],
    ) -> None:
        current_value = getattr(target, field_name)
        if current_value == new_value:
            return
        changes.append((field_name, self._stringify_value(current_value), self._stringify_value(new_value)))
        setattr(target, field_name, new_value)

    @staticmethod
    def _stringify_value(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return str(value)

    @staticmethod
    def _calculate_stage_days(start_date: date | None, end_date: date | None) -> int | None:
        if not start_date or not end_date:
            return None
        return max((end_date - start_date).days, 0)

    @staticmethod
    def _add_months(source_date: date, months: int) -> date:
        month_index = source_date.month - 1 + months
        year = source_date.year + month_index // 12
        month = month_index % 12 + 1
        day = min(source_date.day, monthrange(year, month)[1])
        return date(year, month, day)

    @staticmethod
    def _resolve_default_estado(db: Session) -> EstadoProceso | None:
        estado = db.scalar(
            select(EstadoProceso).where(EstadoProceso.codigo.in_(DEFAULT_ACTIVE_STATUS_CODES))
        )
        if estado is not None:
            return estado

        lowered_names = [name.lower() for name in DEFAULT_ACTIVE_STATUS_NAMES]
        return db.scalar(
            select(EstadoProceso).where(
                or_(*[EstadoProceso.nombre.ilike(name) for name in lowered_names])
            )
        )

    @staticmethod
    def _resolve_indagacion_type(db: Session) -> TipoProceso | None:
        tipo = db.scalar(select(TipoProceso).where(TipoProceso.codigo == "IP"))
        if tipo is not None:
            return tipo
        return db.scalar(select(TipoProceso).where(TipoProceso.nombre.ilike("%indagacion preliminar%")))

    @staticmethod
    def _resolve_type(db: Session, code: str) -> TipoProceso | None:
        code = (code or "").strip().upper()
        tipo = db.scalar(select(TipoProceso).where(TipoProceso.codigo == code))
        if tipo is not None:
            return tipo
        labels = {
            "PRF_ORDINARIO": "%prf ordinario%",
            "PRF_VERBAL": "%prf verbal%",
            "COBRO_COACTIVO": "%cobro coactivo%",
        }
        pattern = labels.get(code)
        if not pattern:
            return None
        return db.scalar(select(TipoProceso).where(TipoProceso.nombre.ilike(pattern)))

    @staticmethod
    def _ensure_unique_process_number(db: Session, type_id: int, numero_expediente: str) -> None:
        existing = db.scalar(
            select(Proceso).where(
                Proceso.tipo_proceso_id == type_id,
                Proceso.numero_expediente == numero_expediente,
            )
        )
        if existing is not None:
            raise ValueError("Ya existe un proceso del módulo destino con ese número de expediente.")

    def _build_transition_process(
        self,
        *,
        db: Session,
        source_process: Proceso,
        target_type: TipoProceso,
        numero_expediente: str,
        fecha_inicio: date,
        observacion: str | None,
    ) -> Proceso:
        estado = self._resolve_default_estado(db)
        related_number = self._module_reference(source_process) or source_process.numero_expediente
        return Proceso(
            tipo_proceso_id=target_type.id,
            estado_proceso_id=estado.id if estado else None,
            numero_expediente=numero_expediente,
            numero_expediente_relacionado=related_number,
            entidad_afectada_id=source_process.entidad_afectada_id,
            fecha_hecho=source_process.fecha_hecho,
            fecha_inicio=fecha_inicio,
            fecha_caducidad=source_process.fecha_caducidad,
            fecha_prescripcion=source_process.fecha_prescripcion,
            responsable_id=source_process.responsable_id,
            observaciones=observacion.strip() if observacion and observacion.strip() else None,
        )

    def _add_transition_observations(
        self,
        *,
        db: Session,
        source_process: Proceso,
        source_module: str,
        source_message: str,
        target_process_id: int,
        target_module: str,
        target_message: str,
        user_id: int | None,
    ) -> None:
        db.add(
            Observacion(
                proceso_id=source_process.id,
                modulo=source_module,
                comentario=source_message,
                tipo="TRANSICION",
                usuario_id=user_id,
                importante=True,
            )
        )
        db.add(
            Observacion(
                proceso_id=target_process_id,
                modulo=target_module,
                comentario=target_message,
                tipo="TRANSICION",
                usuario_id=user_id,
                importante=True,
            )
        )
