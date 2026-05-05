from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import EntidadAfectada, EstadoProceso, Hallazgo, HistorialCambio, Observacion, Proceso
from app.models import TipoProceso
from app.schemas.imports import (
    HallazgoCommitResponse,
    HallazgoPreviewRow,
    HallazgoValidationResponse,
    ImportIssue,
)
from app.services.imports.base import (
    is_blankish,
    load_first_sheet,
    normalize_text,
    parse_excel_date,
    truthy_flag,
)


EXPECTED_HEADERS = [
    "Nro. Hallazgo",
    "Fecha ocurrencia del hecho",
    "Fecha de traslado",
    "Fecha de Caducidad",
    "Entidad Afectada",
    "Observaciones",
    "DEVOLUCION A AUDITOR",
    "ARCHIVO",
    "APERTURA IP",
    "APERTURA PRF",
]


class ImportValidationError(Exception):
    def __init__(self, response: HallazgoValidationResponse):
        super().__init__("El archivo contiene errores de validacion.")
        self.response = response


class ConfigurationError(Exception):
    pass


@dataclass(slots=True)
class HallazgoRow:
    row_number: int
    numero_hallazgo: str
    entidad_afectada: str
    fecha_hecho: object
    fecha_traslado: object
    fecha_caducidad: object
    observaciones: str | None
    devolucion_a_auditor: bool
    archivo: bool
    apertura_ip: bool
    apertura_prf: bool


class HallazgosImportService:
    tipo_proceso_codes = ("HALLAZGO", "HALLAZGOS")
    default_estado_codes = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
    default_estado_names = ("En tramite", "En trámite", "Activo", "Abierto")

    def validate(self, filename: str, file_content: bytes) -> HallazgoValidationResponse:
        rows, errors = self._extract_rows(file_content=file_content)
        preview = [
            HallazgoPreviewRow(
                row_number=row.row_number,
                numero_hallazgo=row.numero_hallazgo,
                entidad_afectada=row.entidad_afectada,
                fecha_hecho=row.fecha_hecho,
                fecha_traslado=row.fecha_traslado,
                fecha_caducidad=row.fecha_caducidad,
                observaciones=row.observaciones,
                devolucion_a_auditor=row.devolucion_a_auditor,
                archivo=row.archivo,
                apertura_ip=row.apertura_ip,
                apertura_prf=row.apertura_prf,
            )
            for row in rows[:25]
        ]
        return HallazgoValidationResponse(
            filename=filename,
            total_rows=len(rows) + len({error.row_number for error in errors}),
            valid_rows=len(rows),
            error_count=len(errors),
            errors=errors,
            preview=preview,
        )

    def commit(
        self,
        db: Session,
        filename: str,
        file_content: bytes,
        usuario_id: int | None = None,
        overwrite_observations: bool = False,
    ) -> HallazgoCommitResponse:
        validation = self.validate(filename=filename, file_content=file_content)
        if validation.error_count:
            raise ImportValidationError(validation)

        rows, _ = self._extract_rows(file_content=file_content)
        tipo_proceso = self._resolve_tipo_proceso(db)
        estado = self._resolve_default_estado(db)

        created_entities = 0
        created_processes = 0
        updated_processes = 0
        created_hallazgos = 0
        updated_hallazgos = 0
        created_observations = 0

        try:
            for row in rows:
                entidad, entidad_creada = self._get_or_create_entity(db, row.entidad_afectada)
                created_entities += int(entidad_creada)

                proceso = db.scalar(
                    select(Proceso).where(
                        Proceso.tipo_proceso_id == tipo_proceso.id,
                        Proceso.numero_expediente == row.numero_hallazgo,
                    )
                )

                if proceso is None:
                    proceso = Proceso(
                        tipo_proceso_id=tipo_proceso.id,
                        estado_proceso_id=estado.id if estado else None,
                        numero_expediente=row.numero_hallazgo,
                        entidad_afectada_id=entidad.id,
                        fecha_hecho=row.fecha_hecho,
                        fecha_inicio=row.fecha_traslado,
                        fecha_caducidad=row.fecha_caducidad,
                        observaciones=row.observaciones,
                    )
                    db.add(proceso)
                    db.flush()
                    created_processes += 1
                else:
                    updated_processes += 1
                    proceso.entidad_afectada_id = entidad.id
                    proceso.fecha_hecho = row.fecha_hecho or proceso.fecha_hecho
                    proceso.fecha_inicio = row.fecha_traslado or proceso.fecha_inicio
                    proceso.fecha_caducidad = row.fecha_caducidad or proceso.fecha_caducidad
                    if row.observaciones and (overwrite_observations or not proceso.observaciones):
                        proceso.observaciones = row.observaciones

                hallazgo = db.get(Hallazgo, proceso.id)
                if hallazgo is None:
                    hallazgo = Hallazgo(
                        proceso_id=proceso.id,
                        numero_hallazgo=row.numero_hallazgo,
                        devolucion_a_auditor=row.devolucion_a_auditor,
                        archivo=row.archivo,
                        apertura_ip=row.apertura_ip,
                        apertura_prf=row.apertura_prf,
                    )
                    db.add(hallazgo)
                    created_hallazgos += 1
                else:
                    hallazgo.numero_hallazgo = row.numero_hallazgo
                    hallazgo.devolucion_a_auditor = row.devolucion_a_auditor
                    hallazgo.archivo = row.archivo
                    hallazgo.apertura_ip = row.apertura_ip
                    hallazgo.apertura_prf = row.apertura_prf
                    updated_hallazgos += 1

                if row.observaciones:
                    db.add(
                        Observacion(
                            proceso_id=proceso.id,
                            modulo="hallazgos",
                            comentario=row.observaciones,
                            tipo="IMPORTACION_EXCEL",
                            usuario_id=usuario_id,
                            importante=False,
                        )
                    )
                    created_observations += 1

                db.add(
                    HistorialCambio(
                        tabla_afectada="hallazgos",
                        registro_id=proceso.id,
                        campo="importacion_excel",
                        valor_anterior=None,
                        valor_nuevo=f"{filename}: {row.numero_hallazgo}",
                        usuario_id=usuario_id,
                    )
                )

            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise

        return HallazgoCommitResponse(
            filename=filename,
            processed_rows=len(rows),
            created_entities=created_entities,
            created_processes=created_processes,
            updated_processes=updated_processes,
            created_hallazgos=created_hallazgos,
            updated_hallazgos=updated_hallazgos,
            created_observations=created_observations,
        )

    def _extract_rows(self, file_content: bytes) -> tuple[list[HallazgoRow], list[ImportIssue]]:
        worksheet = load_first_sheet(file_content)
        iterator = worksheet.iter_rows(min_row=1, values_only=True)
        raw_headers = next(iterator, None)
        if raw_headers is None:
            return [], [ImportIssue(row_number=1, field=None, message="El archivo esta vacio.")]

        headers = {normalize_text(value): index for index, value in enumerate(raw_headers) if value}
        errors: list[ImportIssue] = []
        missing_headers = [header for header in EXPECTED_HEADERS if normalize_text(header) not in headers]
        if missing_headers:
            for header in missing_headers:
                errors.append(
                    ImportIssue(
                        row_number=1,
                        field=header,
                        message="No se encontro este encabezado en el archivo Excel.",
                    )
                )
            return [], errors

        rows: list[HallazgoRow] = []
        for excel_row_number, values in enumerate(iterator, start=2):
            if self._row_is_empty(values):
                continue

            row_errors: list[ImportIssue] = []
            numero_hallazgo = self._get_cell(headers, values, "Nro. Hallazgo")
            entidad_afectada = self._get_cell(headers, values, "Entidad Afectada")
            observaciones = self._get_cell(headers, values, "Observaciones")

            if not numero_hallazgo:
                row_errors.append(
                    ImportIssue(
                        row_number=excel_row_number,
                        field="Nro. Hallazgo",
                        message="El numero de hallazgo es obligatorio.",
                    )
                )
            if not entidad_afectada:
                row_errors.append(
                    ImportIssue(
                        row_number=excel_row_number,
                        field="Entidad Afectada",
                        message="La entidad afectada es obligatoria.",
                    )
                )
            fecha_hecho = parse_excel_date(
                self._get_cell(headers, values, "Fecha ocurrencia del hecho", normalize=False)
            )
            fecha_traslado = parse_excel_date(
                self._get_cell(headers, values, "Fecha de traslado", normalize=False)
            )
            fecha_caducidad = parse_excel_date(
                self._get_cell(headers, values, "Fecha de Caducidad", normalize=False)
            )

            for field_name, raw_value, parsed_value in (
                ("Fecha ocurrencia del hecho", self._get_cell(headers, values, "Fecha ocurrencia del hecho", normalize=False), fecha_hecho),
                ("Fecha de traslado", self._get_cell(headers, values, "Fecha de traslado", normalize=False), fecha_traslado),
                ("Fecha de Caducidad", self._get_cell(headers, values, "Fecha de Caducidad", normalize=False), fecha_caducidad),
            ):
                if not is_blankish(raw_value) and parsed_value is None:
                    row_errors.append(
                        ImportIssue(
                            row_number=excel_row_number,
                            field=field_name,
                            message="No fue posible interpretar la fecha en esta celda.",
                        )
                    )

            if row_errors:
                errors.extend(row_errors)
                continue

            rows.append(
                HallazgoRow(
                    row_number=excel_row_number,
                    numero_hallazgo=numero_hallazgo,
                    entidad_afectada=entidad_afectada,
                    fecha_hecho=fecha_hecho,
                    fecha_traslado=fecha_traslado,
                    fecha_caducidad=fecha_caducidad,
                    observaciones=observaciones,
                    devolucion_a_auditor=truthy_flag(
                        self._get_cell(headers, values, "DEVOLUCION A AUDITOR", normalize=False)
                    ),
                    archivo=truthy_flag(self._get_cell(headers, values, "ARCHIVO", normalize=False)),
                    apertura_ip=truthy_flag(
                        self._get_cell(headers, values, "APERTURA IP", normalize=False)
                    ),
                    apertura_prf=truthy_flag(
                        self._get_cell(headers, values, "APERTURA PRF", normalize=False)
                    ),
                )
            )

        return rows, errors

    @staticmethod
    def _row_is_empty(values: tuple[object, ...]) -> bool:
        return all(value in (None, "") for value in values)

    @staticmethod
    def _get_cell(
        headers: dict[str | None, int],
        values: tuple[object, ...],
        header_name: str,
        *,
        normalize: bool = True,
    ) -> object:
        index = headers.get(normalize_text(header_name))
        if index is None or index >= len(values):
            return None
        value = values[index]
        return normalize_text(value) if normalize else value

    def _resolve_tipo_proceso(self, db: Session) -> TipoProceso:
        tipo_proceso = db.scalar(
            select(TipoProceso).where(TipoProceso.codigo.in_(self.tipo_proceso_codes))
        )
        if tipo_proceso is not None:
            return tipo_proceso

        tipo_proceso = db.scalar(
            select(TipoProceso).where(func.lower(TipoProceso.nombre).like("%hallazgo%"))
        )
        if tipo_proceso is None:
            raise ConfigurationError(
                "No se encontro un tipo de proceso para Hallazgos. "
                "Carga los catalogos minimos antes de importar."
            )
        return tipo_proceso

    def _resolve_default_estado(self, db: Session) -> EstadoProceso | None:
        estado = db.scalar(select(EstadoProceso).where(EstadoProceso.codigo.in_(self.default_estado_codes)))
        if estado is not None:
            return estado

        lowered_names = [name.lower() for name in self.default_estado_names]
        return db.scalar(select(EstadoProceso).where(func.lower(EstadoProceso.nombre).in_(lowered_names)))

    @staticmethod
    def _get_or_create_entity(db: Session, nombre: str) -> tuple[EntidadAfectada, bool]:
        normalized = nombre.strip()
        entity = db.scalar(
            select(EntidadAfectada).where(func.lower(EntidadAfectada.nombre) == normalized.lower())
        )
        if entity is not None:
            return entity, False

        entity = EntidadAfectada(nombre=normalized)
        db.add(entity)
        db.flush()
        return entity, True
