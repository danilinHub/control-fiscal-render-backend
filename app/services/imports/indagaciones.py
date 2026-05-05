from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    EntidadAfectada,
    EstadoProceso,
    HistorialCambio,
    IndagacionPreliminar,
    Observacion,
    Proceso,
    TipoProceso,
)
from app.schemas.imports import (
    ImportIssue,
    IndagacionCommitResponse,
    IndagacionPreviewRow,
    IndagacionValidationResponse,
)
from app.services.imports.base import is_blankish, load_first_sheet, normalize_text, parse_excel_date
from app.services.imports.hallazgos import ConfigurationError, ImportValidationError


EXPECTED_HEADERS = [
    "1 Nro. Expediente",
    "2-Entidad afectada",
    "Fecha del hecho",
    "Fecha de caducidad",
    "Apertura IP",
    "Límite decisión IP",
    "practica de pruebas",
    "Fecha decisión",
    "fecha de observaciones",
    "Actuaciones / Observaciones",
]


@dataclass(slots=True)
class IndagacionRow:
    row_number: int
    numero_expediente: str
    entidad_afectada: str
    fecha_hecho: object
    fecha_caducidad: object
    fecha_apertura_ip: object
    fecha_limite_decision_ip: object
    fecha_practica_pruebas: object
    fecha_decision: object
    fecha_observacion: object
    observaciones: str | None


class IndagacionesImportService:
    tipo_proceso_codes = ("IP", "INDAGACION_PRELIMINAR")
    default_estado_codes = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
    default_estado_names = ("En tramite", "En trámite", "Activo", "Abierto")

    def validate(self, filename: str, file_content: bytes) -> IndagacionValidationResponse:
        rows, errors = self._extract_rows(file_content=file_content)
        preview = [
            IndagacionPreviewRow(
                row_number=row.row_number,
                numero_expediente=row.numero_expediente,
                entidad_afectada=row.entidad_afectada,
                fecha_hecho=row.fecha_hecho,
                fecha_caducidad=row.fecha_caducidad,
                fecha_apertura_ip=row.fecha_apertura_ip,
                fecha_limite_decision_ip=row.fecha_limite_decision_ip,
                fecha_practica_pruebas=row.fecha_practica_pruebas,
                fecha_decision=row.fecha_decision,
                fecha_observacion=row.fecha_observacion,
                observaciones=row.observaciones,
            )
            for row in rows[:25]
        ]
        return IndagacionValidationResponse(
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
    ) -> IndagacionCommitResponse:
        validation = self.validate(filename=filename, file_content=file_content)
        if validation.error_count:
            raise ImportValidationError(validation)

        rows, _ = self._extract_rows(file_content=file_content)
        tipo_proceso = self._resolve_tipo_proceso(db)
        estado = self._resolve_default_estado(db)

        created_entities = 0
        created_processes = 0
        updated_processes = 0
        created_indagaciones = 0
        updated_indagaciones = 0
        created_observations = 0

        try:
            for row in rows:
                entidad, entidad_creada = self._get_or_create_entity(db, row.entidad_afectada)
                created_entities += int(entidad_creada)

                proceso = db.scalar(
                    select(Proceso).where(
                        Proceso.tipo_proceso_id == tipo_proceso.id,
                        Proceso.numero_expediente == row.numero_expediente,
                    )
                )

                if proceso is None:
                    proceso = Proceso(
                        tipo_proceso_id=tipo_proceso.id,
                        estado_proceso_id=estado.id if estado else None,
                        numero_expediente=row.numero_expediente,
                        entidad_afectada_id=entidad.id,
                        fecha_hecho=row.fecha_hecho,
                        fecha_inicio=row.fecha_apertura_ip,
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
                    proceso.fecha_inicio = row.fecha_apertura_ip or proceso.fecha_inicio
                    proceso.fecha_caducidad = row.fecha_caducidad or proceso.fecha_caducidad
                    if row.observaciones and (overwrite_observations or not proceso.observaciones):
                        proceso.observaciones = row.observaciones

                detalle = db.get(IndagacionPreliminar, proceso.id)
                if detalle is None:
                    detalle = IndagacionPreliminar(
                        proceso_id=proceso.id,
                        fecha_apertura_ip=row.fecha_apertura_ip,
                        fecha_limite_decision_ip=row.fecha_limite_decision_ip,
                        fecha_practica_pruebas=row.fecha_practica_pruebas,
                        fecha_decision=row.fecha_decision,
                    )
                    db.add(detalle)
                    created_indagaciones += 1
                else:
                    detalle.fecha_apertura_ip = row.fecha_apertura_ip
                    detalle.fecha_limite_decision_ip = row.fecha_limite_decision_ip
                    detalle.fecha_practica_pruebas = row.fecha_practica_pruebas
                    detalle.fecha_decision = row.fecha_decision
                    updated_indagaciones += 1

                if row.observaciones:
                    db.add(
                        Observacion(
                            proceso_id=proceso.id,
                            modulo="indagaciones_preliminares",
                            comentario=row.observaciones,
                            tipo="IMPORTACION_EXCEL",
                            usuario_id=usuario_id,
                            importante=False,
                            fecha=row.fecha_observacion,
                        )
                    )
                    created_observations += 1

                db.add(
                    HistorialCambio(
                        tabla_afectada="indagaciones_preliminares",
                        registro_id=proceso.id,
                        campo="importacion_excel",
                        valor_anterior=None,
                        valor_nuevo=f"{filename}: {row.numero_expediente}",
                        usuario_id=usuario_id,
                    )
                )

            db.commit()
        except SQLAlchemyError:
            db.rollback()
            raise

        return IndagacionCommitResponse(
            filename=filename,
            processed_rows=len(rows),
            created_entities=created_entities,
            created_processes=created_processes,
            updated_processes=updated_processes,
            created_indagaciones=created_indagaciones,
            updated_indagaciones=updated_indagaciones,
            created_observations=created_observations,
        )

    def _extract_rows(self, file_content: bytes) -> tuple[list[IndagacionRow], list[ImportIssue]]:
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

        rows: list[IndagacionRow] = []
        for excel_row_number, values in enumerate(iterator, start=2):
            if self._row_is_empty(values):
                continue

            row_errors: list[ImportIssue] = []
            numero_expediente = self._get_cell(headers, values, "1 Nro. Expediente")
            entidad_afectada = self._get_cell(headers, values, "2-Entidad afectada")
            observaciones = self._get_cell(headers, values, "Actuaciones / Observaciones")

            if not numero_expediente:
                row_errors.append(
                    ImportIssue(
                        row_number=excel_row_number,
                        field="1 Nro. Expediente",
                        message="El numero de expediente es obligatorio.",
                    )
                )
            if not entidad_afectada:
                row_errors.append(
                    ImportIssue(
                        row_number=excel_row_number,
                        field="2-Entidad afectada",
                        message="La entidad afectada es obligatoria.",
                    )
                )

            fecha_hecho_raw = self._get_cell(headers, values, "Fecha del hecho", normalize=False)
            fecha_caducidad_raw = self._get_cell(headers, values, "Fecha de caducidad", normalize=False)
            fecha_apertura_ip_raw = self._get_cell(headers, values, "Apertura IP", normalize=False)
            fecha_limite_decision_ip_raw = self._get_cell(
                headers, values, "Límite decisión IP", normalize=False
            )
            fecha_practica_pruebas_raw = self._get_cell(
                headers, values, "practica de pruebas", normalize=False
            )
            fecha_decision_raw = self._get_cell(headers, values, "Fecha decisión", normalize=False)
            fecha_observacion_raw = self._get_cell(
                headers, values, "fecha de observaciones", normalize=False
            )

            fecha_hecho = parse_excel_date(fecha_hecho_raw)
            fecha_caducidad = parse_excel_date(fecha_caducidad_raw)
            fecha_apertura_ip = parse_excel_date(fecha_apertura_ip_raw)
            fecha_limite_decision_ip = parse_excel_date(fecha_limite_decision_ip_raw)
            fecha_practica_pruebas = parse_excel_date(fecha_practica_pruebas_raw)
            fecha_decision = parse_excel_date(fecha_decision_raw)
            fecha_observacion = parse_excel_date(fecha_observacion_raw)

            for field_name, raw_value, parsed_value in (
                ("Fecha del hecho", fecha_hecho_raw, fecha_hecho),
                ("Fecha de caducidad", fecha_caducidad_raw, fecha_caducidad),
                ("Apertura IP", fecha_apertura_ip_raw, fecha_apertura_ip),
                ("Límite decisión IP", fecha_limite_decision_ip_raw, fecha_limite_decision_ip),
                ("practica de pruebas", fecha_practica_pruebas_raw, fecha_practica_pruebas),
                ("Fecha decisión", fecha_decision_raw, fecha_decision),
                ("fecha de observaciones", fecha_observacion_raw, fecha_observacion),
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
                IndagacionRow(
                    row_number=excel_row_number,
                    numero_expediente=numero_expediente,
                    entidad_afectada=entidad_afectada,
                    fecha_hecho=fecha_hecho,
                    fecha_caducidad=fecha_caducidad,
                    fecha_apertura_ip=fecha_apertura_ip,
                    fecha_limite_decision_ip=fecha_limite_decision_ip,
                    fecha_practica_pruebas=fecha_practica_pruebas,
                    fecha_decision=fecha_decision,
                    fecha_observacion=fecha_observacion,
                    observaciones=observaciones,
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
            select(TipoProceso).where(func.lower(TipoProceso.nombre).like("%indag%preliminar%"))
        )
        if tipo_proceso is None:
            raise ConfigurationError(
                "No se encontro un tipo de proceso para Indagacion Preliminar."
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
