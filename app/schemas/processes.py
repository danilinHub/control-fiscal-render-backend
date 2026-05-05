from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class CatalogOption(BaseModel):
    id: int
    code: str
    name: str
    description: str | None = None


class ProcessListItem(BaseModel):
    id: int
    numero_expediente: str
    numero_expediente_relacionado: str | None = None
    tipo_proceso_codigo: str
    tipo_proceso_nombre: str
    estado_proceso_id: int | None = None
    estado_proceso_codigo: str | None = None
    estado_proceso_nombre: str | None = None
    entidad_afectada: str | None = None
    fecha_hecho: date | None = None
    fecha_inicio: date | None = None
    fecha_caducidad: date | None = None
    fecha_prescripcion: date | None = None
    responsable_id: int | None = None
    responsable_nombre: str | None = None
    observaciones: str | None = None
    eliminado: bool = False
    eliminado_at: datetime | None = None
    updated_at: datetime | None = None
    current_module_table: str | None = None


class StageItem(BaseModel):
    id: int
    nombre_etapa: str | None = None
    fecha_inicio: date | None = None
    fecha_limite: date | None = None
    fecha_cierre: date | None = None
    estado: str | None = None
    dias_duracion: int | None = None
    observaciones: str | None = None


class ObservationItem(BaseModel):
    id: int
    modulo: str | None = None
    comentario: str
    tipo: str | None = None
    usuario_id: int | None = None
    importante: bool = False
    fecha: datetime | None = None


class ChangeLogItem(BaseModel):
    id: int
    tabla_afectada: str | None = None
    registro_id: int | None = None
    campo: str | None = None
    valor_anterior: str | None = None
    valor_nuevo: str | None = None
    usuario_id: int | None = None
    fecha: datetime | None = None


class ProcessRelationItem(BaseModel):
    id: int
    tipo_relacion: str
    tipo_relacion_nombre: str
    direccion: str
    observaciones: str | None = None
    usuario_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    proceso_relacionado: ProcessListItem


class ProcessDetailResponse(BaseModel):
    process: ProcessListItem
    available_statuses: list[CatalogOption] = Field(default_factory=list)
    available_responsables: list[CatalogOption] = Field(default_factory=list)
    available_relation_types: list[CatalogOption] = Field(default_factory=list)
    module_table: str | None = None
    module_detail: dict[str, Any] = Field(default_factory=dict)
    can_transition_to_indagacion: bool = False
    can_transition_to_prf: bool = False
    can_transition_to_cobro: bool = False
    related_processes: list[ProcessListItem] = Field(default_factory=list)
    manual_relations: list[ProcessRelationItem] = Field(default_factory=list)
    etapas: list[StageItem] = Field(default_factory=list)
    observaciones: list[ObservationItem] = Field(default_factory=list)
    historial: list[ChangeLogItem] = Field(default_factory=list)


class ProcessCatalogResponse(BaseModel):
    tipos_proceso: list[CatalogOption] = Field(default_factory=list)
    estados_proceso: list[CatalogOption] = Field(default_factory=list)
    responsables: list[CatalogOption] = Field(default_factory=list)
    entidades_afectadas: list[CatalogOption] = Field(default_factory=list)


class ProcessListResponse(BaseModel):
    total: int
    page: int = 1
    page_size: int = 20
    total_pages: int = 1
    items: list[ProcessListItem] = Field(default_factory=list)


class ResponsableWorkloadItem(BaseModel):
    responsable_id: int | None = None
    responsable_nombre: str
    responsable_email: str | None = None
    rol_nombre: str | None = None
    total_procesos: int = 0
    activos: int = 0
    vencidos: int = 0
    proximos: int = 0
    archivados: int = 0
    en_papelera: int = 0


class ResponsableWorkloadResponse(BaseModel):
    generated_at: datetime | None = None
    total_responsables: int = 0
    total_procesos: int = 0
    sin_responsable: int = 0
    items: list[ResponsableWorkloadItem] = Field(default_factory=list)


class ProcessStatusUpdateRequest(BaseModel):
    estado_proceso_id: int
    usuario_id: int | None = 1
    observacion: str | None = None


class ProcessStageCreateRequest(BaseModel):
    nombre_etapa: str = Field(min_length=3, max_length=150)
    fecha_inicio: date | None = None
    fecha_limite: date | None = None
    estado: str | None = Field(default="PENDIENTE", max_length=50)
    dias_duracion: int | None = Field(default=None, ge=0, le=3650)
    observaciones: str | None = None
    usuario_id: int | None = 1


class ProcessStageUpdateRequest(BaseModel):
    nombre_etapa: str = Field(min_length=3, max_length=150)
    fecha_inicio: date | None = None
    fecha_limite: date | None = None
    fecha_cierre: date | None = None
    estado: str | None = Field(default=None, max_length=50)
    dias_duracion: int | None = Field(default=None, ge=0, le=3650)
    observaciones: str | None = None
    usuario_id: int | None = 1


class ProcessStageCloseRequest(BaseModel):
    fecha_cierre: date | None = None
    observacion: str | None = None
    usuario_id: int | None = 1


class ProcessCreateRequest(BaseModel):
    tipo_proceso_id: int
    estado_proceso_id: int | None = None
    numero_expediente: str
    numero_expediente_relacionado: str | None = None
    entidad_afectada: str | None = None
    entidad_afectada_nit: str | None = None
    fecha_hecho: date | None = None
    fecha_inicio: date | None = None
    fecha_caducidad: date | None = None
    fecha_prescripcion: date | None = None
    responsable_id: int | None = None
    observaciones: str | None = None
    module_detail: dict[str, Any] = Field(default_factory=dict)
    usuario_id: int | None = 1


class ProcessUpdateRequest(BaseModel):
    estado_proceso_id: int | None = None
    numero_expediente: str
    numero_expediente_relacionado: str | None = None
    entidad_afectada: str | None = None
    entidad_afectada_nit: str | None = None
    fecha_hecho: date | None = None
    fecha_inicio: date | None = None
    fecha_caducidad: date | None = None
    fecha_prescripcion: date | None = None
    responsable_id: int | None = None
    observaciones: str | None = None
    module_detail: dict[str, Any] = Field(default_factory=dict)
    usuario_id: int | None = 1


class ProcessObservationCreateRequest(BaseModel):
    comentario: str
    tipo: str | None = "ACTUACION"
    modulo: str | None = None
    usuario_id: int | None = 1
    importante: bool = False


class ProcessRelationCreateRequest(BaseModel):
    proceso_relacionado_id: int
    tipo_relacion: str = Field(min_length=3, max_length=50)
    observaciones: str | None = None
    usuario_id: int | None = 1


class ProcessRelationUpdateRequest(BaseModel):
    proceso_relacionado_id: int
    tipo_relacion: str = Field(min_length=3, max_length=50)
    observaciones: str | None = None
    usuario_id: int | None = 1


class HallazgoToIndagacionRequest(BaseModel):
    numero_expediente: str
    fecha_apertura: date | None = None
    usuario_id: int | None = 1
    observacion: str | None = None


class IndagacionToPrfRequest(BaseModel):
    destino: str = Field(min_length=4, max_length=30)
    numero_expediente: str
    fecha_apertura: date | None = None
    usuario_id: int | None = 1
    observacion: str | None = None


class PrfToCobroRequest(BaseModel):
    numero_expediente: str
    fecha_apertura: date | None = None
    usuario_id: int | None = 1
    observacion: str | None = None


class ProcessActionResponse(BaseModel):
    ok: bool = True
    message: str
    process: ProcessDetailResponse
    related_process_id: int | None = None


class ProcessDeleteResponse(BaseModel):
    ok: bool = True
    message: str
    deleted_process_id: int
