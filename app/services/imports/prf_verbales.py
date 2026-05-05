from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    EntidadAfectada,
    EstadoProceso,
    HistorialCambio,
    Observacion,
    PrfVerbal,
    Proceso,
    TipoProceso,
)
from app.schemas.imports import (
    ImportIssue,
    PrfVerbalCommitResponse,
    PrfVerbalPreviewRow,
    PrfVerbalValidationResponse,
)
from app.services.imports.base import is_blankish, load_first_sheet, normalize_text, parse_excel_date
from app.services.imports.hallazgos import ConfigurationError, ImportValidationError


EXPECTED_HEADERS = [
    "Nro. Expediente",
    "No. indagación preliminar",
    "Fecha ocurrencia del hecho",
    "Fecha recibo traslado hallazgo",
    "Fecha de Caducidad",
    "Fecha Riesgo de Prescripción",
    "Fecha auto de apertura e imputación",
    "Fecha ultima notificación auto apertura e imputación",
    "Entidad afectada",
    "Fecha vinculación al representante legal de la compañía de seguros",
    "Fecha inicio de audiencia de descargos",
    "Fecha decreto pruebas en audiencia de descargos",
    "Fecha terminación audiencia de descargos",
    "Fecha inicio audiencia de decisión",
    "No. de nulidades decretadas",
    "Fecha de fallo",
    "Fallo",
    "Cuantía del fallo en primera o única instancia",
    "Fecha sustentación de recursos",
    "Fecha providencia resuelve recurso reposición",
    "Sentido decisión recurso reposición",
    "Última fecha notificación providencia resuelve reposición",
    "Fecha envío a segunda instancia para resolver apelación",
    "Fecha providencia resuelve recurso apelación",
    "Sentido decisión recurso de apelación",
    "Última fecha notificación providencia resuelve apelación",
    "Fecha envío grado de consulta",
    "Tipo decisión en grado de consulta",
    "Fecha decisión grado de consulta",
    "Cuantía fallo con responsabilidad fiscal definitivo",
    "Valor recaudado durante el trámite del proceso",
    "Fecha ejecutoría decisión de fondo",
    "Fecha traslado a jurisdicción coactiva",
    "Fecha de terminación anormal del proceso",
    "Causa de terminación anormal del proceso",
    "Estado del proceso al final del período rendido",
    "Fecha observaciones",
    "Observaciones",
]


@dataclass(slots=True)
class PrfVerbalRow:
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
    fecha_audiencia: date | None
    fecha_pruebas: date | None
    fecha_fallo: date | None
    resultado: str | None
    fecha_observacion: date | None
    observaciones: str | None


class PrfVerbalesImportService:
    tipo_proceso_codes = ("PRF_VERBAL",)
    default_estado_codes = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
    default_estado_names = ("En tramite", "En trámite", "Activo", "Abierto")

    def validate(self, filename: str, file_content: bytes) -> PrfVerbalValidationResponse:
        rows, errors = self._extract_rows(file_content=file_content)
        preview = [
            PrfVerbalPreviewRow(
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
                fecha_audiencia=row.fecha_audiencia,
                fecha_pruebas=row.fecha_pruebas,
                fecha_fallo=row.fecha_fallo,
                resultado=row.resultado,
                observaciones=row.observaciones,
            )
            for row in rows[:25]
        ]
        return PrfVerbalValidationResponse(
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
    ) -> PrfVerbalCommitResponse:
        validation = self.validate(filename=filename, file_content=file_content)
        if validation.error_count:
            raise ImportValidationError(validation)

        rows, _ = self._extract_rows(file_content=file_content)
        tipo_proceso = self._resolve_tipo_proceso(db)
        estado = self._resolve_default_estado(db)

        created_entities = 0
        created_processes = 0
        updated_processes = 0
        created_prf_verbales = 0
        updated_prf_verbales = 0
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

                detalle = db.get(PrfVerbal, proceso.id)
                if detalle is None:
                    detalle = PrfVerbal(
                        proceso_id=proceso.id,
                        fecha_auto_apertura=row.fecha_auto_apertura,
                        fecha_notificacion=row.fecha_notificacion,
                        fecha_audiencia=row.fecha_audiencia,
                        fecha_pruebas=row.fecha_pruebas,
                        fecha_fallo=row.fecha_fallo,
                        resultado=row.resultado,
                    )
                    db.add(detalle)
                    created_prf_verbales += 1
                else:
                    detalle.fecha_auto_apertura = row.fecha_auto_apertura
                    detalle.fecha_notificacion = row.fecha_notificacion
                    detalle.fecha_audiencia = row.fecha_audiencia
                    detalle.fecha_pruebas = row.fecha_pruebas
                    detalle.fecha_fallo = row.fecha_fallo
                    detalle.resultado = row.resultado
                    updated_prf_verbales += 1

                if row.observaciones:
                    db.add(
                        Observacion(
                            proceso_id=proceso.id,
                            modulo="prf_verbales",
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
                        tabla_afectada="prf_verbales",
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

        return PrfVerbalCommitResponse(
            filename=filename,
            processed_rows=len(rows),
            created_entities=created_entities,
            created_processes=created_processes,
            updated_processes=updated_processes,
            created_prf_verbales=created_prf_verbales,
            updated_prf_verbales=updated_prf_verbales,
            created_observations=created_observations,
        )

    def _extract_rows(self, file_content: bytes) -> tuple[list[PrfVerbalRow], list[ImportIssue]]:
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

        rows: list[PrfVerbalRow] = []
        for excel_row_number, values in enumerate(iterator, start=2):
            if self._row_is_empty(values):
                continue

            row_errors: list[ImportIssue] = []
            numero_expediente = self._get_cell(headers, values, "Nro. Expediente")
            entidad_afectada = self._get_cell(headers, values, "Entidad afectada")
            numero_indagacion_preliminar = self._get_cell(
                headers, values, "No. indagación preliminar"
            )

            if not numero_expediente and not entidad_afectada:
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
                        field="Entidad afectada",
                        message="La entidad afectada es obligatoria.",
                    )
                )

            fecha_hecho_raw = self._get_cell(headers, values, "Fecha ocurrencia del hecho", normalize=False)
            fecha_recibo_traslado_raw = self._get_cell(
                headers, values, "Fecha recibo traslado hallazgo", normalize=False
            )
            fecha_caducidad_raw = self._get_cell(headers, values, "Fecha de Caducidad", normalize=False)
            fecha_prescripcion_raw = self._get_cell(
                headers, values, "Fecha Riesgo de Prescripción", normalize=False
            )
            fecha_auto_apertura_raw = self._get_cell(
                headers, values, "Fecha auto de apertura e imputación", normalize=False
            )
            fecha_notificacion_raw = self._get_cell(
                headers, values, "Fecha ultima notificación auto apertura e imputación", normalize=False
            )
            fecha_vinculacion_seguro_raw = self._get_cell(
                headers,
                values,
                "Fecha vinculación al representante legal de la compañía de seguros",
                normalize=False,
            )
            fecha_audiencia_raw = self._get_cell(
                headers, values, "Fecha inicio de audiencia de descargos", normalize=False
            )
            fecha_pruebas_raw = self._get_cell(
                headers, values, "Fecha decreto pruebas en audiencia de descargos", normalize=False
            )
            fecha_terminacion_descargos_raw = self._get_cell(
                headers, values, "Fecha terminación audiencia de descargos", normalize=False
            )
            fecha_inicio_decision_raw = self._get_cell(
                headers, values, "Fecha inicio audiencia de decisión", normalize=False
            )
            nulidades = self._get_cell(headers, values, "No. de nulidades decretadas")
            fecha_fallo_raw = self._get_cell(headers, values, "Fecha de fallo", normalize=False)
            resultado = self._get_cell(headers, values, "Fallo")
            cuantia_fallo_primera = self._get_cell(
                headers, values, "Cuantía del fallo en primera o única instancia"
            )
            fecha_recursos_raw = self._get_cell(
                headers, values, "Fecha sustentación de recursos", normalize=False
            )
            fecha_reposicion_raw = self._get_cell(
                headers, values, "Fecha providencia resuelve recurso reposición", normalize=False
            )
            sentido_reposicion = self._get_cell(
                headers, values, "Sentido decisión recurso reposición"
            )
            fecha_notificacion_reposicion_raw = self._get_cell(
                headers,
                values,
                "Última fecha notificación providencia resuelve reposición",
                normalize=False,
            )
            fecha_envio_apelacion_raw = self._get_cell(
                headers,
                values,
                "Fecha envío a segunda instancia para resolver apelación",
                normalize=False,
            )
            fecha_apelacion_raw = self._get_cell(
                headers, values, "Fecha providencia resuelve recurso apelación", normalize=False
            )
            sentido_apelacion = self._get_cell(
                headers, values, "Sentido decisión recurso de apelación"
            )
            fecha_notificacion_apelacion_raw = self._get_cell(
                headers,
                values,
                "Última fecha notificación providencia resuelve apelación",
                normalize=False,
            )
            fecha_envio_consulta_raw = self._get_cell(
                headers, values, "Fecha envío grado de consulta", normalize=False
            )
            tipo_decision_consulta = self._get_cell(
                headers, values, "Tipo decisión en grado de consulta"
            )
            fecha_decision_consulta_raw = self._get_cell(
                headers, values, "Fecha decisión grado de consulta", normalize=False
            )
            cuantia_fallo_definitivo = self._get_cell(
                headers, values, "Cuantía fallo con responsabilidad fiscal definitivo"
            )
            valor_recaudado = self._get_cell(
                headers, values, "Valor recaudado durante el trámite del proceso"
            )
            fecha_ejecutoria_raw = self._get_cell(
                headers, values, "Fecha ejecutoría decisión de fondo", normalize=False
            )
            fecha_traslado_coactiva_raw = self._get_cell(
                headers, values, "Fecha traslado a jurisdicción coactiva", normalize=False
            )
            fecha_terminacion_anormal_raw = self._get_cell(
                headers, values, "Fecha de terminación anormal del proceso", normalize=False
            )
            causa_terminacion = self._get_cell(
                headers, values, "Causa de terminación anormal del proceso"
            )
            estado_periodo = self._get_cell(
                headers, values, "Estado del proceso al final del período rendido"
            )
            fecha_observacion_raw = self._get_cell(
                headers, values, "Fecha observaciones", normalize=False
            )
            observaciones_raw = self._get_cell(headers, values, "Observaciones")

            fecha_hecho = parse_excel_date(fecha_hecho_raw)
            fecha_recibo_traslado = parse_excel_date(fecha_recibo_traslado_raw)
            fecha_caducidad = parse_excel_date(fecha_caducidad_raw)
            fecha_prescripcion = parse_excel_date(fecha_prescripcion_raw)
            fecha_auto_apertura = parse_excel_date(fecha_auto_apertura_raw)
            fecha_notificacion = parse_excel_date(fecha_notificacion_raw)
            fecha_vinculacion_seguro = parse_excel_date(fecha_vinculacion_seguro_raw)
            fecha_audiencia = parse_excel_date(fecha_audiencia_raw)
            fecha_pruebas = parse_excel_date(fecha_pruebas_raw)
            fecha_terminacion_descargos = parse_excel_date(fecha_terminacion_descargos_raw)
            fecha_inicio_decision = parse_excel_date(fecha_inicio_decision_raw)
            fecha_fallo = parse_excel_date(fecha_fallo_raw)
            fecha_recursos = parse_excel_date(fecha_recursos_raw)
            fecha_reposicion = parse_excel_date(fecha_reposicion_raw)
            fecha_notificacion_reposicion = parse_excel_date(fecha_notificacion_reposicion_raw)
            fecha_envio_apelacion = parse_excel_date(fecha_envio_apelacion_raw)
            fecha_apelacion = parse_excel_date(fecha_apelacion_raw)
            fecha_notificacion_apelacion = parse_excel_date(fecha_notificacion_apelacion_raw)
            fecha_envio_consulta = parse_excel_date(fecha_envio_consulta_raw)
            fecha_decision_consulta = parse_excel_date(fecha_decision_consulta_raw)
            fecha_ejecutoria = parse_excel_date(fecha_ejecutoria_raw)
            fecha_traslado_coactiva = parse_excel_date(fecha_traslado_coactiva_raw)
            fecha_terminacion_anormal = parse_excel_date(fecha_terminacion_anormal_raw)
            fecha_observacion = parse_excel_date(fecha_observacion_raw)

            for field_name, raw_value, parsed_value in (
                ("Fecha ocurrencia del hecho", fecha_hecho_raw, fecha_hecho),
                ("Fecha recibo traslado hallazgo", fecha_recibo_traslado_raw, fecha_recibo_traslado),
                ("Fecha de Caducidad", fecha_caducidad_raw, fecha_caducidad),
                ("Fecha Riesgo de Prescripción", fecha_prescripcion_raw, fecha_prescripcion),
                ("Fecha auto de apertura e imputación", fecha_auto_apertura_raw, fecha_auto_apertura),
                (
                    "Fecha ultima notificación auto apertura e imputación",
                    fecha_notificacion_raw,
                    fecha_notificacion,
                ),
                (
                    "Fecha vinculación al representante legal de la compañía de seguros",
                    fecha_vinculacion_seguro_raw,
                    fecha_vinculacion_seguro,
                ),
                ("Fecha inicio de audiencia de descargos", fecha_audiencia_raw, fecha_audiencia),
                (
                    "Fecha decreto pruebas en audiencia de descargos",
                    fecha_pruebas_raw,
                    fecha_pruebas,
                ),
                (
                    "Fecha terminación audiencia de descargos",
                    fecha_terminacion_descargos_raw,
                    fecha_terminacion_descargos,
                ),
                ("Fecha inicio audiencia de decisión", fecha_inicio_decision_raw, fecha_inicio_decision),
                ("Fecha de fallo", fecha_fallo_raw, fecha_fallo),
                ("Fecha sustentación de recursos", fecha_recursos_raw, fecha_recursos),
                (
                    "Fecha providencia resuelve recurso reposición",
                    fecha_reposicion_raw,
                    fecha_reposicion,
                ),
                (
                    "Última fecha notificación providencia resuelve reposición",
                    fecha_notificacion_reposicion_raw,
                    fecha_notificacion_reposicion,
                ),
                (
                    "Fecha envío a segunda instancia para resolver apelación",
                    fecha_envio_apelacion_raw,
                    fecha_envio_apelacion,
                ),
                (
                    "Fecha providencia resuelve recurso apelación",
                    fecha_apelacion_raw,
                    fecha_apelacion,
                ),
                (
                    "Última fecha notificación providencia resuelve apelación",
                    fecha_notificacion_apelacion_raw,
                    fecha_notificacion_apelacion,
                ),
                ("Fecha envío grado de consulta", fecha_envio_consulta_raw, fecha_envio_consulta),
                (
                    "Fecha decisión grado de consulta",
                    fecha_decision_consulta_raw,
                    fecha_decision_consulta,
                ),
                ("Fecha ejecutoría decisión de fondo", fecha_ejecutoria_raw, fecha_ejecutoria),
                (
                    "Fecha traslado a jurisdicción coactiva",
                    fecha_traslado_coactiva_raw,
                    fecha_traslado_coactiva,
                ),
                (
                    "Fecha de terminación anormal del proceso",
                    fecha_terminacion_anormal_raw,
                    fecha_terminacion_anormal,
                ),
                ("Fecha observaciones", fecha_observacion_raw, fecha_observacion),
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

            observaciones = self._build_observaciones(
                fecha_vinculacion_seguro=fecha_vinculacion_seguro,
                fecha_terminacion_descargos=fecha_terminacion_descargos,
                fecha_inicio_decision=fecha_inicio_decision,
                nulidades=nulidades,
                cuantia_fallo_primera=cuantia_fallo_primera,
                fecha_recursos=fecha_recursos,
                fecha_reposicion=fecha_reposicion,
                sentido_reposicion=sentido_reposicion,
                fecha_notificacion_reposicion=fecha_notificacion_reposicion,
                fecha_envio_apelacion=fecha_envio_apelacion,
                fecha_apelacion=fecha_apelacion,
                sentido_apelacion=sentido_apelacion,
                fecha_notificacion_apelacion=fecha_notificacion_apelacion,
                fecha_envio_consulta=fecha_envio_consulta,
                tipo_decision_consulta=tipo_decision_consulta,
                fecha_decision_consulta=fecha_decision_consulta,
                cuantia_fallo_definitivo=cuantia_fallo_definitivo,
                valor_recaudado=valor_recaudado,
                fecha_ejecutoria=fecha_ejecutoria,
                fecha_traslado_coactiva=fecha_traslado_coactiva,
                fecha_terminacion_anormal=fecha_terminacion_anormal,
                causa_terminacion=causa_terminacion,
                estado_periodo=estado_periodo,
                observaciones=observaciones_raw,
            )

            rows.append(
                PrfVerbalRow(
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
                    fecha_audiencia=fecha_audiencia,
                    fecha_pruebas=fecha_pruebas,
                    fecha_fallo=fecha_fallo,
                    resultado=resultado,
                    fecha_observacion=fecha_observacion,
                    observaciones=observaciones,
                )
            )

        return rows, errors

    @staticmethod
    def _build_observaciones(
        *,
        fecha_vinculacion_seguro: date | None,
        fecha_terminacion_descargos: date | None,
        fecha_inicio_decision: date | None,
        nulidades: str | None,
        cuantia_fallo_primera: str | None,
        fecha_recursos: date | None,
        fecha_reposicion: date | None,
        sentido_reposicion: str | None,
        fecha_notificacion_reposicion: date | None,
        fecha_envio_apelacion: date | None,
        fecha_apelacion: date | None,
        sentido_apelacion: str | None,
        fecha_notificacion_apelacion: date | None,
        fecha_envio_consulta: date | None,
        tipo_decision_consulta: str | None,
        fecha_decision_consulta: date | None,
        cuantia_fallo_definitivo: str | None,
        valor_recaudado: str | None,
        fecha_ejecutoria: date | None,
        fecha_traslado_coactiva: date | None,
        fecha_terminacion_anormal: date | None,
        causa_terminacion: str | None,
        estado_periodo: str | None,
        observaciones: str | None,
    ) -> str | None:
        fragments: list[str] = []
        _append_date_fragment(
            fragments,
            "Fecha vinculacion al representante legal de la compañia de seguros",
            fecha_vinculacion_seguro,
        )
        _append_date_fragment(
            fragments,
            "Fecha terminacion audiencia de descargos",
            fecha_terminacion_descargos,
        )
        _append_date_fragment(fragments, "Fecha inicio audiencia de decision", fecha_inicio_decision)
        _append_text_fragment(fragments, "Nulidades decretadas", nulidades)
        _append_text_fragment(
            fragments,
            "Cuantia del fallo en primera o unica instancia",
            cuantia_fallo_primera,
        )
        _append_date_fragment(fragments, "Fecha sustentacion de recursos", fecha_recursos)
        _append_date_fragment(
            fragments,
            "Fecha providencia resuelve recurso reposicion",
            fecha_reposicion,
        )
        _append_text_fragment(fragments, "Sentido decision recurso reposicion", sentido_reposicion)
        _append_date_fragment(
            fragments,
            "Ultima fecha notificacion providencia resuelve reposicion",
            fecha_notificacion_reposicion,
        )
        _append_date_fragment(
            fragments,
            "Fecha envio a segunda instancia para resolver apelacion",
            fecha_envio_apelacion,
        )
        _append_date_fragment(
            fragments,
            "Fecha providencia resuelve recurso apelacion",
            fecha_apelacion,
        )
        _append_text_fragment(fragments, "Sentido decision recurso de apelacion", sentido_apelacion)
        _append_date_fragment(
            fragments,
            "Ultima fecha notificacion providencia resuelve apelacion",
            fecha_notificacion_apelacion,
        )
        _append_date_fragment(fragments, "Fecha envio grado de consulta", fecha_envio_consulta)
        _append_text_fragment(
            fragments,
            "Tipo decision en grado de consulta",
            tipo_decision_consulta,
        )
        _append_date_fragment(
            fragments,
            "Fecha decision grado de consulta",
            fecha_decision_consulta,
        )
        _append_text_fragment(
            fragments,
            "Cuantia fallo con responsabilidad fiscal definitivo",
            cuantia_fallo_definitivo,
        )
        _append_text_fragment(
            fragments,
            "Valor recaudado durante el tramite del proceso",
            valor_recaudado,
        )
        _append_date_fragment(fragments, "Fecha ejecutoria decision de fondo", fecha_ejecutoria)
        _append_date_fragment(
            fragments,
            "Fecha traslado a jurisdiccion coactiva",
            fecha_traslado_coactiva,
        )
        _append_date_fragment(
            fragments,
            "Fecha de terminacion anormal del proceso",
            fecha_terminacion_anormal,
        )
        _append_text_fragment(
            fragments,
            "Causa de terminacion anormal del proceso",
            causa_terminacion,
        )
        _append_text_fragment(
            fragments,
            "Estado del proceso al final del periodo rendido",
            estado_periodo,
        )
        if observaciones:
            fragments.append(observaciones)

        if not fragments:
            return None
        return " | ".join(fragments)

    @staticmethod
    def _row_is_empty(values: tuple[object, ...]) -> bool:
        return all(is_blankish(value) for value in values)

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
            select(TipoProceso).where(func.lower(TipoProceso.nombre).like("%prf%verbal%"))
        )
        if tipo_proceso is None:
            raise ConfigurationError("No se encontro un tipo de proceso para PRF Verbal.")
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


def _append_date_fragment(fragments: list[str], label: str, value: date | None) -> None:
    if value is not None:
        fragments.append(f"{label}: {value.isoformat()}")


def _append_text_fragment(fragments: list[str], label: str, value: Any) -> None:
    normalized = normalize_text(value)
    if normalized:
        fragments.append(f"{label}: {normalized}")
