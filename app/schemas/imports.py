from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class ImportIssue(BaseModel):
    row_number: int
    field: str | None = None
    message: str


class HallazgoPreviewRow(BaseModel):
    row_number: int
    numero_hallazgo: str
    entidad_afectada: str
    fecha_hecho: date | None = None
    fecha_traslado: date | None = None
    fecha_caducidad: date | None = None
    observaciones: str | None = None
    devolucion_a_auditor: bool = False
    archivo: bool = False
    apertura_ip: bool = False
    apertura_prf: bool = False


class HallazgoValidationResponse(BaseModel):
    module: str = "hallazgos"
    filename: str
    total_rows: int
    valid_rows: int
    error_count: int
    errors: list[ImportIssue] = Field(default_factory=list)
    preview: list[HallazgoPreviewRow] = Field(default_factory=list)


class HallazgoCommitResponse(BaseModel):
    module: str = "hallazgos"
    filename: str
    processed_rows: int
    created_entities: int
    created_processes: int
    updated_processes: int
    created_hallazgos: int
    updated_hallazgos: int
    created_observations: int


class IndagacionPreviewRow(BaseModel):
    row_number: int
    numero_expediente: str
    entidad_afectada: str
    fecha_hecho: date | None = None
    fecha_caducidad: date | None = None
    fecha_apertura_ip: date | None = None
    fecha_limite_decision_ip: date | None = None
    fecha_practica_pruebas: date | None = None
    fecha_decision: date | None = None
    fecha_observacion: date | None = None
    observaciones: str | None = None


class IndagacionValidationResponse(BaseModel):
    module: str = "indagaciones_preliminares"
    filename: str
    total_rows: int
    valid_rows: int
    error_count: int
    errors: list[ImportIssue] = Field(default_factory=list)
    preview: list[IndagacionPreviewRow] = Field(default_factory=list)


class IndagacionCommitResponse(BaseModel):
    module: str = "indagaciones_preliminares"
    filename: str
    processed_rows: int
    created_entities: int
    created_processes: int
    updated_processes: int
    created_indagaciones: int
    updated_indagaciones: int
    created_observations: int


class PrfOrdinarioPreviewRow(BaseModel):
    row_number: int
    numero_expediente: str
    entidad_afectada: str
    numero_indagacion_preliminar: str | None = None
    fecha_hecho: date | None = None
    fecha_recibo_traslado: date | None = None
    fecha_caducidad: date | None = None
    fecha_prescripcion: date | None = None
    fecha_auto_apertura: date | None = None
    fecha_notificacion: date | None = None
    fecha_imputacion: date | None = None
    fecha_pruebas: date | None = None
    fecha_descargos: date | None = None
    fecha_alegatos: date | None = None
    fecha_recursos: date | None = None
    fecha_decision: date | None = None
    traslado_coactiva: bool = False
    observaciones: str | None = None


class PrfOrdinarioValidationResponse(BaseModel):
    module: str = "prf_ordinarios"
    filename: str
    total_rows: int
    valid_rows: int
    error_count: int
    errors: list[ImportIssue] = Field(default_factory=list)
    preview: list[PrfOrdinarioPreviewRow] = Field(default_factory=list)


class PrfOrdinarioCommitResponse(BaseModel):
    module: str = "prf_ordinarios"
    filename: str
    processed_rows: int
    created_entities: int
    created_processes: int
    updated_processes: int
    created_prf_ordinarios: int
    updated_prf_ordinarios: int
    created_observations: int


class PrfVerbalPreviewRow(BaseModel):
    row_number: int
    numero_expediente: str
    entidad_afectada: str
    numero_indagacion_preliminar: str | None = None
    fecha_hecho: date | None = None
    fecha_recibo_traslado: date | None = None
    fecha_caducidad: date | None = None
    fecha_prescripcion: date | None = None
    fecha_auto_apertura: date | None = None
    fecha_notificacion: date | None = None
    fecha_audiencia: date | None = None
    fecha_pruebas: date | None = None
    fecha_fallo: date | None = None
    resultado: str | None = None
    observaciones: str | None = None


class PrfVerbalValidationResponse(BaseModel):
    module: str = "prf_verbales"
    filename: str
    total_rows: int
    valid_rows: int
    error_count: int
    errors: list[ImportIssue] = Field(default_factory=list)
    preview: list[PrfVerbalPreviewRow] = Field(default_factory=list)


class PrfVerbalCommitResponse(BaseModel):
    module: str = "prf_verbales"
    filename: str
    processed_rows: int
    created_entities: int
    created_processes: int
    updated_processes: int
    created_prf_verbales: int
    updated_prf_verbales: int
    created_observations: int


class CobroCoactivoPreviewRow(BaseModel):
    row_number: int
    numero_expediente: str
    numero_proceso_origen: str | None = None
    entidad_afectada: str
    fecha_hecho: date | None = None
    fecha_inicio: date | None = None
    fecha_mandamiento_pago: date | None = None
    fecha_notificacion: date | None = None
    fecha_excepciones: date | None = None
    fecha_resolucion: date | None = None
    valor_total: Decimal | None = None
    valor_recaudado: Decimal | None = None
    estado: str | None = None
    observaciones: str | None = None


class CobroCoactivoValidationResponse(BaseModel):
    module: str = "cobros_coactivos"
    filename: str
    total_rows: int
    valid_rows: int
    error_count: int
    errors: list[ImportIssue] = Field(default_factory=list)
    preview: list[CobroCoactivoPreviewRow] = Field(default_factory=list)


class CobroCoactivoCommitResponse(BaseModel):
    module: str = "cobros_coactivos"
    filename: str
    processed_rows: int
    created_entities: int
    created_processes: int
    updated_processes: int
    created_cobros_coactivos: int
    updated_cobros_coactivos: int
    created_observations: int


class PasfPreviewRow(BaseModel):
    row_number: int
    numero_expediente: str
    entidad_afectada: str | None = None
    fecha_hecho: date | None = None
    fecha_traslado: date | None = None
    fecha_caducidad: date | None = None
    fecha_apertura: date | None = None
    fecha_pruebas: date | None = None
    fecha_alegatos: date | None = None
    fecha_decision: date | None = None
    tipo_sancion: str | None = None
    cuantia: Decimal | None = None
    observaciones: str | None = None


class PasfValidationResponse(BaseModel):
    module: str = "pasf"
    filename: str
    total_rows: int
    valid_rows: int
    error_count: int
    errors: list[ImportIssue] = Field(default_factory=list)
    preview: list[PasfPreviewRow] = Field(default_factory=list)


class PasfCommitResponse(BaseModel):
    module: str = "pasf"
    filename: str
    processed_rows: int
    created_entities: int
    created_processes: int
    updated_processes: int
    created_pasf: int
    updated_pasf: int
    created_observations: int
