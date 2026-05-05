from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    EntidadAfectada,
    EstadoProceso,
    HistorialCambio,
    Observacion,
    PrfOrdinario,
    Proceso,
    TipoProceso,
)
from app.schemas.imports import (
    ImportIssue,
    PrfOrdinarioCommitResponse,
    PrfOrdinarioPreviewRow,
    PrfOrdinarioValidationResponse,
)
from app.services.imports.base import is_blankish, load_first_sheet, normalize_text, parse_excel_date
from app.services.imports.hallazgos import ConfigurationError, ImportValidationError


EXPECTED_HEADERS = [
    "Nro. Expediente",
    "No. indagación preliminar",
    "Fecha ocurrencia del hecho",
    "Fecha recibo traslado",
    "Fecha Caducidad",
    "Fecha Prescripcion",
    "Entidad Afectada",
    "Fecha Auto Archivo",
    "Fecha auto de apertura PRF",
    "NOTIFICACION",
    "Auto de Imputacion",
    "ETAPA DE DESCARGOS",
    "ETAPA PROBATORIA",
    "recurso a pruebas",
    "Decisión",
    "Fecha presentación de recursos",
    "Fecha auto resuelve recurso de reposición",
    "Sentido de la decisión recurso de reposición",
    "Fecha auto resuelve recurso de apelación",
    "Sentido de la decisión recurso de apelación",
    "Fecha envío grado de consulta",
    "Tipo decisión en grado de consulta",
    "Fecha decisión en grado de consulta",
    "Fecha traslado a jurisdicción coactiva",
    "Causa terminación anormal del proceso",
    "fecha de observacion",
    "Observaciones",
]


@dataclass(slots=True)
class PrfOrdinarioRow:
    row_number: int
    numero_expediente: str
    entidad_afectada: str
    numero_indagacion_preliminar: str | None
    fecha_hecho: date | None
    fecha_recibo_traslado: date | None
    fecha_caducidad: date | None
    fecha_prescripcion: date | None
    fecha_auto_apertura: date | None
    fecha_notificacion: date | None
    fecha_imputacion: date | None
    fecha_pruebas: date | None
    fecha_descargos: date | None
    fecha_alegatos: date | None
    fecha_recursos: date | None
    fecha_decision: date | None
    traslado_coactiva: bool
    fecha_observacion: date | None
    observaciones: str | None


class PrfOrdinariosImportService:
    tipo_proceso_codes = ("PRF_ORDINARIO",)
    default_estado_codes = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
    default_estado_names = ("En tramite", "En trámite", "Activo", "Abierto")

    def validate(self, filename: str, file_content: bytes) -> PrfOrdinarioValidationResponse:
        rows, errors = self._extract_rows(file_content=file_content)
        preview = [
            PrfOrdinarioPreviewRow(
                row_number=row.row_number,
                numero_expediente=row.numero_expediente,
                entidad_afectada=row.entidad_afectada,
                numero_indagacion_preliminar=row.numero_indagacion_preliminar,
                fecha_hecho=row.fecha_hecho,
                fecha_recibo_traslado=row.fecha_recibo_traslado,
                fecha_caducidad=row.fecha_caducidad,
                fecha_prescripcion=row.fecha_prescripcion,
                fecha_auto_apertura=row.fecha_auto_apertura,
                fecha_notificacion=row.fecha_notificacion,
                fecha_imputacion=row.fecha_imputacion,
                fecha_pruebas=row.fecha_pruebas,
                fecha_descargos=row.fecha_descargos,
                fecha_alegatos=row.fecha_alegatos,
                fecha_recursos=row.fecha_recursos,
                fecha_decision=row.fecha_decision,
                traslado_coactiva=row.traslado_coactiva,
                observaciones=row.observaciones,
            )
            for row in rows[:25]
        ]
        return PrfOrdinarioValidationResponse(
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
    ) -> PrfOrdinarioCommitResponse:
        validation = self.validate(filename=filename, file_content=file_content)
        if validation.error_count:
            raise ImportValidationError(validation)

        rows, _ = self._extract_rows(file_content=file_content)
        tipo_proceso = self._resolve_tipo_proceso(db)
        estado = self._resolve_default_estado(db)

        created_entities = 0
        created_processes = 0
        updated_processes = 0
        created_prf_ordinarios = 0
        updated_prf_ordinarios = 0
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
                        numero_expediente_relacionado=row.numero_indagacion_preliminar,
                        entidad_afectada_id=entidad.id,
                        fecha_hecho=row.fecha_hecho,
                        fecha_inicio=row.fecha_auto_apertura or row.fecha_recibo_traslado,
                        fecha_caducidad=row.fecha_caducidad,
                        fecha_prescripcion=row.fecha_prescripcion,
                        observaciones=row.observaciones,
                    )
                    db.add(proceso)
                    db.flush()
                    created_processes += 1
                else:
                    updated_processes += 1
                    proceso.entidad_afectada_id = entidad.id
                    proceso.numero_expediente_relacionado = (
                        row.numero_indagacion_preliminar or proceso.numero_expediente_relacionado
                    )
                    proceso.fecha_hecho = row.fecha_hecho or proceso.fecha_hecho
                    proceso.fecha_inicio = (
                        row.fecha_auto_apertura or row.fecha_recibo_traslado or proceso.fecha_inicio
                    )
                    proceso.fecha_caducidad = row.fecha_caducidad or proceso.fecha_caducidad
                    proceso.fecha_prescripcion = row.fecha_prescripcion or proceso.fecha_prescripcion
                    if row.observaciones and (overwrite_observations or not proceso.observaciones):
                        proceso.observaciones = row.observaciones

                detalle = db.get(PrfOrdinario, proceso.id)
                if detalle is None:
                    detalle = PrfOrdinario(
                        proceso_id=proceso.id,
                        numero_indagacion_preliminar=row.numero_indagacion_preliminar,
                        fecha_auto_apertura=row.fecha_auto_apertura,
                        fecha_notificacion=row.fecha_notificacion,
                        fecha_imputacion=row.fecha_imputacion,
                        fecha_pruebas=row.fecha_pruebas,
                        fecha_descargos=row.fecha_descargos,
                        fecha_alegatos=row.fecha_alegatos,
                        fecha_recursos=row.fecha_recursos,
                        fecha_decision=row.fecha_decision,
                        traslado_coactiva=row.traslado_coactiva,
                    )
                    db.add(detalle)
                    created_prf_ordinarios += 1
                else:
                    detalle.numero_indagacion_preliminar = row.numero_indagacion_preliminar
                    detalle.fecha_auto_apertura = row.fecha_auto_apertura
                    detalle.fecha_notificacion = row.fecha_notificacion
                    detalle.fecha_imputacion = row.fecha_imputacion
                    detalle.fecha_pruebas = row.fecha_pruebas
                    detalle.fecha_descargos = row.fecha_descargos
                    detalle.fecha_alegatos = row.fecha_alegatos
                    detalle.fecha_recursos = row.fecha_recursos
                    detalle.fecha_decision = row.fecha_decision
                    detalle.traslado_coactiva = row.traslado_coactiva
                    updated_prf_ordinarios += 1

                if row.observaciones:
                    db.add(
                        Observacion(
                            proceso_id=proceso.id,
                            modulo="prf_ordinarios",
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
                        tabla_afectada="prf_ordinarios",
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

        return PrfOrdinarioCommitResponse(
            filename=filename,
            processed_rows=len(rows),
            created_entities=created_entities,
            created_processes=created_processes,
            updated_processes=updated_processes,
            created_prf_ordinarios=created_prf_ordinarios,
            updated_prf_ordinarios=updated_prf_ordinarios,
            created_observations=created_observations,
        )

    def _extract_rows(self, file_content: bytes) -> tuple[list[PrfOrdinarioRow], list[ImportIssue]]:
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

        rows: list[PrfOrdinarioRow] = []
        for excel_row_number, values in enumerate(iterator, start=2):
            if self._row_is_empty(values):
                continue

            row_errors: list[ImportIssue] = []
            numero_expediente = self._get_cell(headers, values, "Nro. Expediente")
            entidad_afectada = self._get_cell(headers, values, "Entidad Afectada")
            numero_indagacion_preliminar = self._get_cell(
                headers, values, "No. indagación preliminar"
            )

            if numero_expediente and numero_expediente.lower().startswith("cantidad:"):
                continue

            if not numero_expediente:
                row_errors.append(
                    ImportIssue(
                        row_number=excel_row_number,
                        field="Nro. Expediente",
                        message="El numero de expediente es obligatorio.",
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

            fecha_hecho_raw = self._get_cell(
                headers, values, "Fecha ocurrencia del hecho", normalize=False
            )
            fecha_recibo_traslado_raw = self._get_cell(
                headers, values, "Fecha recibo traslado", normalize=False
            )
            fecha_caducidad_raw = self._get_cell(headers, values, "Fecha Caducidad", normalize=False)
            fecha_prescripcion_raw = self._get_cell(
                headers, values, "Fecha Prescripcion", normalize=False
            )
            fecha_auto_archivo_raw = self._get_cell(
                headers, values, "Fecha Auto Archivo", normalize=False
            )
            fecha_auto_apertura_raw = self._get_cell(
                headers, values, "Fecha auto de apertura PRF", normalize=False
            )
            fecha_notificacion_raw = self._get_cell(headers, values, "NOTIFICACION", normalize=False)
            fecha_imputacion_raw = self._get_cell(
                headers, values, "Auto de Imputacion", normalize=False
            )
            fecha_descargos_raw = self._get_cell(
                headers, values, "ETAPA DE DESCARGOS", normalize=False
            )
            fecha_pruebas_raw = self._get_cell(
                headers, values, "ETAPA PROBATORIA", normalize=False
            )
            fecha_alegatos_raw = self._get_cell(headers, values, "recurso a pruebas", normalize=False)
            decision_raw = self._get_cell(headers, values, "Decisión", normalize=False)
            fecha_recursos_raw = self._get_cell(
                headers, values, "Fecha presentación de recursos", normalize=False
            )
            fecha_reposicion_raw = self._get_cell(
                headers, values, "Fecha auto resuelve recurso de reposición", normalize=False
            )
            sentido_reposicion = self._get_cell(
                headers, values, "Sentido de la decisión recurso de reposición"
            )
            fecha_apelacion_raw = self._get_cell(
                headers, values, "Fecha auto resuelve recurso de apelación", normalize=False
            )
            sentido_apelacion = self._get_cell(
                headers, values, "Sentido de la decisión recurso de apelación"
            )
            fecha_envio_consulta_raw = self._get_cell(
                headers, values, "Fecha envío grado de consulta", normalize=False
            )
            tipo_decision_consulta = self._get_cell(
                headers, values, "Tipo decisión en grado de consulta"
            )
            fecha_decision_consulta_raw = self._get_cell(
                headers, values, "Fecha decisión en grado de consulta", normalize=False
            )
            fecha_traslado_coactiva_raw = self._get_cell(
                headers, values, "Fecha traslado a jurisdicción coactiva", normalize=False
            )
            causa_terminacion = self._get_cell(
                headers, values, "Causa terminación anormal del proceso"
            )
            fecha_observacion_raw = self._get_cell(
                headers, values, "fecha de observacion", normalize=False
            )
            observaciones_raw = self._get_cell(headers, values, "Observaciones")

            fecha_hecho = parse_excel_date(fecha_hecho_raw)
            fecha_hecho_textual = normalize_text(fecha_hecho_raw)
            fecha_hecho_en_rango = bool(
                fecha_hecho is None
                and fecha_hecho_textual
                and self._looks_like_date_range(fecha_hecho_textual)
            )
            fecha_recibo_traslado = parse_excel_date(fecha_recibo_traslado_raw)
            fecha_caducidad = parse_excel_date(fecha_caducidad_raw)
            fecha_prescripcion = parse_excel_date(fecha_prescripcion_raw)
            fecha_auto_archivo = parse_excel_date(fecha_auto_archivo_raw)
            fecha_auto_apertura = parse_excel_date(fecha_auto_apertura_raw)
            fecha_notificacion = parse_excel_date(fecha_notificacion_raw)
            fecha_imputacion = parse_excel_date(fecha_imputacion_raw)
            fecha_descargos = parse_excel_date(fecha_descargos_raw)
            fecha_pruebas = parse_excel_date(fecha_pruebas_raw)
            fecha_alegatos = parse_excel_date(fecha_alegatos_raw)
            fecha_decision = parse_excel_date(decision_raw)
            decision_text = None if fecha_decision is not None else normalize_text(decision_raw)
            fecha_recursos = parse_excel_date(fecha_recursos_raw)
            fecha_reposicion = parse_excel_date(fecha_reposicion_raw)
            fecha_apelacion = parse_excel_date(fecha_apelacion_raw)
            fecha_envio_consulta = parse_excel_date(fecha_envio_consulta_raw)
            fecha_decision_consulta = parse_excel_date(fecha_decision_consulta_raw)
            fecha_traslado_coactiva = parse_excel_date(fecha_traslado_coactiva_raw)
            fecha_observacion = parse_excel_date(fecha_observacion_raw)
            extra_notes: list[str] = []
            if fecha_hecho_en_rango and fecha_hecho_textual:
                extra_notes.append(f"Rango fecha ocurrencia del hecho: {fecha_hecho_textual}")

            for field_name, raw_value, parsed_value in (
                ("Fecha ocurrencia del hecho", fecha_hecho_raw, fecha_hecho),
                ("Fecha recibo traslado", fecha_recibo_traslado_raw, fecha_recibo_traslado),
                ("Fecha Caducidad", fecha_caducidad_raw, fecha_caducidad),
                ("Fecha Prescripcion", fecha_prescripcion_raw, fecha_prescripcion),
                ("Fecha Auto Archivo", fecha_auto_archivo_raw, fecha_auto_archivo),
                ("Fecha auto de apertura PRF", fecha_auto_apertura_raw, fecha_auto_apertura),
                ("NOTIFICACION", fecha_notificacion_raw, fecha_notificacion),
                ("Auto de Imputacion", fecha_imputacion_raw, fecha_imputacion),
                ("ETAPA DE DESCARGOS", fecha_descargos_raw, fecha_descargos),
                ("ETAPA PROBATORIA", fecha_pruebas_raw, fecha_pruebas),
                ("recurso a pruebas", fecha_alegatos_raw, fecha_alegatos),
                ("Fecha presentación de recursos", fecha_recursos_raw, fecha_recursos),
                (
                    "Fecha auto resuelve recurso de reposición",
                    fecha_reposicion_raw,
                    fecha_reposicion,
                ),
                (
                    "Fecha auto resuelve recurso de apelación",
                    fecha_apelacion_raw,
                    fecha_apelacion,
                ),
                ("Fecha envío grado de consulta", fecha_envio_consulta_raw, fecha_envio_consulta),
                (
                    "Fecha decisión en grado de consulta",
                    fecha_decision_consulta_raw,
                    fecha_decision_consulta,
                ),
                (
                    "Fecha traslado a jurisdicción coactiva",
                    fecha_traslado_coactiva_raw,
                    fecha_traslado_coactiva,
                ),
                ("fecha de observacion", fecha_observacion_raw, fecha_observacion),
            ):
                if not is_blankish(raw_value) and parsed_value is None:
                    if field_name == "Fecha ocurrencia del hecho" and fecha_hecho_en_rango:
                        continue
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

            observaciones = self._build_observaciones(
                fecha_auto_archivo=fecha_auto_archivo,
                decision_text=decision_text,
                fecha_decision=fecha_decision,
                fecha_reposicion=fecha_reposicion,
                sentido_reposicion=sentido_reposicion,
                fecha_apelacion=fecha_apelacion,
                sentido_apelacion=sentido_apelacion,
                fecha_envio_consulta=fecha_envio_consulta,
                tipo_decision_consulta=tipo_decision_consulta,
                fecha_decision_consulta=fecha_decision_consulta,
                fecha_traslado_coactiva=fecha_traslado_coactiva,
                causa_terminacion=causa_terminacion,
                observaciones=observaciones_raw,
                extra_notes=extra_notes,
            )

            rows.append(
                PrfOrdinarioRow(
                    row_number=excel_row_number,
                    numero_expediente=numero_expediente,
                    entidad_afectada=entidad_afectada,
                    numero_indagacion_preliminar=numero_indagacion_preliminar,
                    fecha_hecho=fecha_hecho,
                    fecha_recibo_traslado=fecha_recibo_traslado,
                    fecha_caducidad=fecha_caducidad,
                    fecha_prescripcion=fecha_prescripcion,
                    fecha_auto_apertura=fecha_auto_apertura,
                    fecha_notificacion=fecha_notificacion,
                    fecha_imputacion=fecha_imputacion,
                    fecha_pruebas=fecha_pruebas,
                    fecha_descargos=fecha_descargos,
                    fecha_alegatos=fecha_alegatos,
                    fecha_recursos=fecha_recursos,
                    fecha_decision=fecha_decision,
                    traslado_coactiva=fecha_traslado_coactiva is not None,
                    fecha_observacion=fecha_observacion,
                    observaciones=observaciones,
                )
            )

        return rows, errors

    @staticmethod
    def _build_observaciones(
        *,
        fecha_auto_archivo: date | None,
        decision_text: str | None,
        fecha_decision: date | None,
        fecha_reposicion: date | None,
        sentido_reposicion: str | None,
        fecha_apelacion: date | None,
        sentido_apelacion: str | None,
        fecha_envio_consulta: date | None,
        tipo_decision_consulta: str | None,
        fecha_decision_consulta: date | None,
        fecha_traslado_coactiva: date | None,
        causa_terminacion: str | None,
        observaciones: str | None,
        extra_notes: list[str],
    ) -> str | None:
        fragments: list[str] = []

        if fecha_auto_archivo:
            fragments.append(f"Fecha Auto Archivo: {fecha_auto_archivo.isoformat()}")
        if decision_text:
            fragments.append(f"Decision: {decision_text}")
        elif fecha_decision:
            fragments.append(f"Fecha decision: {fecha_decision.isoformat()}")
        if fecha_reposicion:
            fragments.append(
                f"Fecha auto resuelve recurso de reposicion: {fecha_reposicion.isoformat()}"
            )
        if sentido_reposicion:
            fragments.append(f"Sentido recurso de reposicion: {sentido_reposicion}")
        if fecha_apelacion:
            fragments.append(
                f"Fecha auto resuelve recurso de apelacion: {fecha_apelacion.isoformat()}"
            )
        if sentido_apelacion:
            fragments.append(f"Sentido recurso de apelacion: {sentido_apelacion}")
        if fecha_envio_consulta:
            fragments.append(f"Fecha envio grado de consulta: {fecha_envio_consulta.isoformat()}")
        if tipo_decision_consulta:
            fragments.append(f"Tipo decision en grado de consulta: {tipo_decision_consulta}")
        if fecha_decision_consulta:
            fragments.append(
                f"Fecha decision en grado de consulta: {fecha_decision_consulta.isoformat()}"
            )
        if fecha_traslado_coactiva:
            fragments.append(
                f"Fecha traslado a jurisdiccion coactiva: {fecha_traslado_coactiva.isoformat()}"
            )
        if causa_terminacion:
            fragments.append(f"Causa terminacion anormal del proceso: {causa_terminacion}")
        fragments.extend(extra_notes)
        if observaciones:
            fragments.append(observaciones)

        if not fragments:
            return None
        return " | ".join(fragments)

    @staticmethod
    def _row_is_empty(values: tuple[object, ...]) -> bool:
        return all(is_blankish(value) for value in values)

    @staticmethod
    def _looks_like_date_range(value: str) -> bool:
        lowered = value.lower()
        return " a " in f" {lowered} " or " al " in f" {lowered} "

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
            select(TipoProceso).where(func.lower(TipoProceso.nombre).like("%prf%ordinario%"))
        )
        if tipo_proceso is None:
            raise ConfigurationError("No se encontro un tipo de proceso para PRF Ordinario.")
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
