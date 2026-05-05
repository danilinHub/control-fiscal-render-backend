from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import EntidadAfectada, EstadoProceso, HistorialCambio, Observacion, Pasf, Proceso, TipoProceso
from app.schemas.imports import ImportIssue, PasfCommitResponse, PasfPreviewRow, PasfValidationResponse
from app.services.imports.base import is_blankish, load_first_sheet, normalize_text, parse_excel_date
from app.services.imports.hallazgos import ConfigurationError, ImportValidationError


EXPECTED_HEADERS = [
    "Nro. Expediente",
    "Fecha ocurrencia del hecho",
    "Fecha de traslado",
    "Fecha de Caducidad",
    "Fecha de auto de apertura / apertura y formulación de cargos",
    "Descripción de los Hechos",
    "Nombre del implicado",
    "Cargo implicado",
    "Entidad donde trabajó el implicado",
    "Fecha comunicación del auto / notificación del auto de apertura y formulación de cargos",
    "Fecha inicio de periodo probatorio",
    "Fecha pronunciamiento sobre las pruebas solicitadas",
    "Fecha práctica de última prueba",
    "Fecha presentación de alegatos",
    "Fecha providencia que resuelve",
    "Sentido de la decisión",
    "Tipo Sanción",
    "Fecha Notificación Decisión",
    "Fecha Presentación Recursos",
    "Fecha auto resuelve recurso de reposición",
    "Sentido auto resuelve recurso reposición",
    "Fecha auto resuelve recurso de apelación",
    "Sentido auto resuelve recurso apelación",
    "Cuantía multa definitiva",
    "Fecha ejecutoria",
    "Valor recaudado",
    "Fecha de archivo por pago",
    "Fecha Traslado a Jurisdicción",
    "Estado del proceso al final del periodo rendido",
    "fecha observaciones",
    "Observaciones",
]


@dataclass(slots=True)
class PasfRow:
    row_number: int
    numero_expediente: str
    entidad_afectada: str | None
    fecha_hecho: date | None
    fecha_traslado: date | None
    fecha_caducidad: date | None
    fecha_apertura: date | None
    fecha_pruebas: date | None
    fecha_alegatos: date | None
    fecha_decision: date | None
    tipo_sancion: str | None
    cuantia: Decimal | None
    fecha_observacion: date | None
    observaciones: str | None


class PasfImportService:
    tipo_proceso_codes = ("PASF",)
    default_estado_codes = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
    default_estado_names = ("En tramite", "En trámite", "Activo", "Abierto")

    def validate(self, filename: str, file_content: bytes) -> PasfValidationResponse:
        rows, errors = self._extract_rows(file_content=file_content)
        preview = [
            PasfPreviewRow(
                row_number=row.row_number,
                numero_expediente=row.numero_expediente,
                entidad_afectada=row.entidad_afectada,
                fecha_hecho=row.fecha_hecho,
                fecha_traslado=row.fecha_traslado,
                fecha_caducidad=row.fecha_caducidad,
                fecha_apertura=row.fecha_apertura,
                fecha_pruebas=row.fecha_pruebas,
                fecha_alegatos=row.fecha_alegatos,
                fecha_decision=row.fecha_decision,
                tipo_sancion=row.tipo_sancion,
                cuantia=row.cuantia,
                observaciones=row.observaciones,
            )
            for row in rows[:25]
        ]
        return PasfValidationResponse(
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
    ) -> PasfCommitResponse:
        validation = self.validate(filename=filename, file_content=file_content)
        if validation.error_count:
            raise ImportValidationError(validation)

        rows, _ = self._extract_rows(file_content=file_content)
        tipo_proceso = self._resolve_tipo_proceso(db)
        estado = self._resolve_default_estado(db)

        created_entities = 0
        created_processes = 0
        updated_processes = 0
        created_pasf = 0
        updated_pasf = 0
        created_observations = 0

        try:
            for row in rows:
                entidad_id: int | None = None
                if row.entidad_afectada:
                    entidad, entidad_creada = self._get_or_create_entity(db, row.entidad_afectada)
                    entidad_id = entidad.id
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
                        entidad_afectada_id=entidad_id,
                        fecha_hecho=row.fecha_hecho,
                        fecha_inicio=row.fecha_apertura or row.fecha_traslado,
                        fecha_caducidad=row.fecha_caducidad,
                        observaciones=row.observaciones,
                    )
                    db.add(proceso)
                    db.flush()
                    created_processes += 1
                else:
                    updated_processes += 1
                    if entidad_id is not None:
                        proceso.entidad_afectada_id = entidad_id
                    proceso.fecha_hecho = row.fecha_hecho or proceso.fecha_hecho
                    proceso.fecha_inicio = row.fecha_apertura or row.fecha_traslado or proceso.fecha_inicio
                    proceso.fecha_caducidad = row.fecha_caducidad or proceso.fecha_caducidad
                    if row.observaciones and (overwrite_observations or not proceso.observaciones):
                        proceso.observaciones = row.observaciones

                detalle = db.get(Pasf, proceso.id)
                if detalle is None:
                    detalle = Pasf(
                        proceso_id=proceso.id,
                        fecha_apertura=row.fecha_apertura,
                        fecha_pruebas=row.fecha_pruebas,
                        fecha_alegatos=row.fecha_alegatos,
                        fecha_decision=row.fecha_decision,
                        tipo_sancion=row.tipo_sancion,
                        cuantia=row.cuantia,
                    )
                    db.add(detalle)
                    created_pasf += 1
                else:
                    detalle.fecha_apertura = row.fecha_apertura
                    detalle.fecha_pruebas = row.fecha_pruebas
                    detalle.fecha_alegatos = row.fecha_alegatos
                    detalle.fecha_decision = row.fecha_decision
                    detalle.tipo_sancion = row.tipo_sancion
                    detalle.cuantia = row.cuantia
                    updated_pasf += 1

                if row.observaciones:
                    db.add(
                        Observacion(
                            proceso_id=proceso.id,
                            modulo="pasf",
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
                        tabla_afectada="pasf",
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

        return PasfCommitResponse(
            filename=filename,
            processed_rows=len(rows),
            created_entities=created_entities,
            created_processes=created_processes,
            updated_processes=updated_processes,
            created_pasf=created_pasf,
            updated_pasf=updated_pasf,
            created_observations=created_observations,
        )

    def _extract_rows(self, file_content: bytes) -> tuple[list[PasfRow], list[ImportIssue]]:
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

        rows: list[PasfRow] = []
        for excel_row_number, values in enumerate(iterator, start=2):
            if self._row_is_empty(values):
                continue

            row_errors: list[ImportIssue] = []
            numero_expediente = self._get_cell(headers, values, "Nro. Expediente")
            entidad_afectada = self._get_cell(headers, values, "Entidad donde trabajó el implicado")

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

            fecha_hecho_raw = self._get_cell(headers, values, "Fecha ocurrencia del hecho", normalize=False)
            fecha_traslado_raw = self._get_cell(headers, values, "Fecha de traslado", normalize=False)
            fecha_caducidad_raw = self._get_cell(headers, values, "Fecha de Caducidad", normalize=False)
            fecha_apertura_raw = self._get_cell(
                headers,
                values,
                "Fecha de auto de apertura / apertura y formulación de cargos",
                normalize=False,
            )
            descripcion_hechos = self._get_cell(headers, values, "Descripción de los Hechos")
            nombre_implicado = self._get_cell(headers, values, "Nombre del implicado")
            cargo_implicado = self._get_cell(headers, values, "Cargo implicado")
            fecha_notificacion_apertura_raw = self._get_cell(
                headers,
                values,
                "Fecha comunicación del auto / notificación del auto de apertura y formulación de cargos",
                normalize=False,
            )
            fecha_inicio_periodo_probatorio_raw = self._get_cell(
                headers, values, "Fecha inicio de periodo probatorio", normalize=False
            )
            fecha_pronunciamiento_pruebas_raw = self._get_cell(
                headers,
                values,
                "Fecha pronunciamiento sobre las pruebas solicitadas",
                normalize=False,
            )
            fecha_ultima_prueba_raw = self._get_cell(
                headers, values, "Fecha práctica de última prueba", normalize=False
            )
            fecha_alegatos_raw = self._get_cell(
                headers, values, "Fecha presentación de alegatos", normalize=False
            )
            fecha_decision_raw = self._get_cell(
                headers, values, "Fecha providencia que resuelve", normalize=False
            )
            sentido_decision = self._get_cell(headers, values, "Sentido de la decisión")
            tipo_sancion = self._get_cell(headers, values, "Tipo Sanción")
            fecha_notificacion_decision_raw = self._get_cell(
                headers, values, "Fecha Notificación Decisión", normalize=False
            )
            fecha_presentacion_recursos_raw = self._get_cell(
                headers, values, "Fecha Presentación Recursos", normalize=False
            )
            fecha_reposicion_raw = self._get_cell(
                headers, values, "Fecha auto resuelve recurso de reposición", normalize=False
            )
            sentido_reposicion = self._get_cell(
                headers, values, "Sentido auto resuelve recurso reposición"
            )
            fecha_apelacion_raw = self._get_cell(
                headers, values, "Fecha auto resuelve recurso de apelación", normalize=False
            )
            sentido_apelacion = self._get_cell(
                headers, values, "Sentido auto resuelve recurso apelación"
            )
            cuantia_raw = self._get_cell(headers, values, "Cuantía multa definitiva", normalize=False)
            fecha_ejecutoria_raw = self._get_cell(headers, values, "Fecha ejecutoria", normalize=False)
            valor_recaudado_raw = self._get_cell(headers, values, "Valor recaudado", normalize=False)
            fecha_archivo_pago_raw = self._get_cell(
                headers, values, "Fecha de archivo por pago", normalize=False
            )
            fecha_traslado_jurisdiccion_raw = self._get_cell(
                headers, values, "Fecha Traslado a Jurisdicción", normalize=False
            )
            estado = self._get_cell(headers, values, "Estado del proceso al final del periodo rendido")
            fecha_observacion_raw = self._get_cell(headers, values, "fecha observaciones", normalize=False)
            observaciones_raw = self._get_cell(headers, values, "Observaciones")

            fecha_hecho = parse_excel_date(fecha_hecho_raw)
            fecha_traslado = parse_excel_date(fecha_traslado_raw)
            fecha_caducidad = parse_excel_date(fecha_caducidad_raw)
            fecha_apertura = parse_excel_date(fecha_apertura_raw)
            fecha_notificacion_apertura = parse_excel_date(fecha_notificacion_apertura_raw)
            fecha_inicio_periodo_probatorio = parse_excel_date(fecha_inicio_periodo_probatorio_raw)
            fecha_pronunciamiento_pruebas = parse_excel_date(fecha_pronunciamiento_pruebas_raw)
            fecha_ultima_prueba = parse_excel_date(fecha_ultima_prueba_raw)
            fecha_pruebas = (
                fecha_ultima_prueba or fecha_pronunciamiento_pruebas or fecha_inicio_periodo_probatorio
            )
            fecha_alegatos = parse_excel_date(fecha_alegatos_raw)
            fecha_decision = parse_excel_date(fecha_decision_raw)
            fecha_notificacion_decision = parse_excel_date(fecha_notificacion_decision_raw)
            fecha_presentacion_recursos = parse_excel_date(fecha_presentacion_recursos_raw)
            fecha_reposicion = parse_excel_date(fecha_reposicion_raw)
            fecha_apelacion = parse_excel_date(fecha_apelacion_raw)
            fecha_ejecutoria = parse_excel_date(fecha_ejecutoria_raw)
            fecha_archivo_pago = parse_excel_date(fecha_archivo_pago_raw)
            fecha_traslado_jurisdiccion = parse_excel_date(fecha_traslado_jurisdiccion_raw)
            fecha_observacion = parse_excel_date(fecha_observacion_raw)
            cuantia = parse_decimal_value(cuantia_raw)
            valor_recaudado = parse_decimal_value(valor_recaudado_raw)

            for field_name, raw_value, parsed_value in (
                ("Fecha ocurrencia del hecho", fecha_hecho_raw, fecha_hecho),
                ("Fecha de traslado", fecha_traslado_raw, fecha_traslado),
                ("Fecha de Caducidad", fecha_caducidad_raw, fecha_caducidad),
                (
                    "Fecha de auto de apertura / apertura y formulación de cargos",
                    fecha_apertura_raw,
                    fecha_apertura,
                ),
                (
                    "Fecha comunicación del auto / notificación del auto de apertura y formulación de cargos",
                    fecha_notificacion_apertura_raw,
                    fecha_notificacion_apertura,
                ),
                (
                    "Fecha inicio de periodo probatorio",
                    fecha_inicio_periodo_probatorio_raw,
                    fecha_inicio_periodo_probatorio,
                ),
                (
                    "Fecha pronunciamiento sobre las pruebas solicitadas",
                    fecha_pronunciamiento_pruebas_raw,
                    fecha_pronunciamiento_pruebas,
                ),
                ("Fecha práctica de última prueba", fecha_ultima_prueba_raw, fecha_ultima_prueba),
                ("Fecha presentación de alegatos", fecha_alegatos_raw, fecha_alegatos),
                ("Fecha providencia que resuelve", fecha_decision_raw, fecha_decision),
                ("Fecha Notificación Decisión", fecha_notificacion_decision_raw, fecha_notificacion_decision),
                ("Fecha Presentación Recursos", fecha_presentacion_recursos_raw, fecha_presentacion_recursos),
                ("Fecha auto resuelve recurso de reposición", fecha_reposicion_raw, fecha_reposicion),
                ("Fecha auto resuelve recurso de apelación", fecha_apelacion_raw, fecha_apelacion),
                ("Fecha ejecutoria", fecha_ejecutoria_raw, fecha_ejecutoria),
                ("Fecha de archivo por pago", fecha_archivo_pago_raw, fecha_archivo_pago),
                ("Fecha Traslado a Jurisdicción", fecha_traslado_jurisdiccion_raw, fecha_traslado_jurisdiccion),
                ("fecha observaciones", fecha_observacion_raw, fecha_observacion),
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
                descripcion_hechos=descripcion_hechos,
                nombre_implicado=nombre_implicado,
                cargo_implicado=cargo_implicado,
                fecha_notificacion_apertura=fecha_notificacion_apertura,
                fecha_inicio_periodo_probatorio=fecha_inicio_periodo_probatorio,
                fecha_pronunciamiento_pruebas=fecha_pronunciamiento_pruebas,
                sentido_decision=sentido_decision,
                fecha_notificacion_decision=fecha_notificacion_decision,
                fecha_presentacion_recursos=fecha_presentacion_recursos,
                fecha_reposicion=fecha_reposicion,
                sentido_reposicion=sentido_reposicion,
                fecha_apelacion=fecha_apelacion,
                sentido_apelacion=sentido_apelacion,
                fecha_ejecutoria=fecha_ejecutoria,
                valor_recaudado=valor_recaudado,
                fecha_archivo_pago=fecha_archivo_pago,
                fecha_traslado_jurisdiccion=fecha_traslado_jurisdiccion,
                estado=estado,
                observaciones=observaciones_raw,
            )

            rows.append(
                PasfRow(
                    row_number=excel_row_number,
                    numero_expediente=numero_expediente,
                    entidad_afectada=entidad_afectada,
                    fecha_hecho=fecha_hecho,
                    fecha_traslado=fecha_traslado,
                    fecha_caducidad=fecha_caducidad,
                    fecha_apertura=fecha_apertura,
                    fecha_pruebas=fecha_pruebas,
                    fecha_alegatos=fecha_alegatos,
                    fecha_decision=fecha_decision,
                    tipo_sancion=tipo_sancion,
                    cuantia=cuantia,
                    fecha_observacion=fecha_observacion,
                    observaciones=observaciones,
                )
            )

        return rows, errors

    @staticmethod
    def _build_observaciones(
        *,
        descripcion_hechos: str | None,
        nombre_implicado: str | None,
        cargo_implicado: str | None,
        fecha_notificacion_apertura: date | None,
        fecha_inicio_periodo_probatorio: date | None,
        fecha_pronunciamiento_pruebas: date | None,
        sentido_decision: str | None,
        fecha_notificacion_decision: date | None,
        fecha_presentacion_recursos: date | None,
        fecha_reposicion: date | None,
        sentido_reposicion: str | None,
        fecha_apelacion: date | None,
        sentido_apelacion: str | None,
        fecha_ejecutoria: date | None,
        valor_recaudado: Decimal | None,
        fecha_archivo_pago: date | None,
        fecha_traslado_jurisdiccion: date | None,
        estado: str | None,
        observaciones: str | None,
    ) -> str | None:
        fragments: list[str] = []
        _append_text_fragment(fragments, "Descripcion de los hechos", descripcion_hechos)
        _append_text_fragment(fragments, "Nombre del implicado", nombre_implicado)
        _append_text_fragment(fragments, "Cargo implicado", cargo_implicado)
        _append_date_fragment(
            fragments,
            "Fecha notificacion apertura y formulacion de cargos",
            fecha_notificacion_apertura,
        )
        _append_date_fragment(
            fragments,
            "Fecha inicio de periodo probatorio",
            fecha_inicio_periodo_probatorio,
        )
        _append_date_fragment(
            fragments,
            "Fecha pronunciamiento sobre las pruebas solicitadas",
            fecha_pronunciamiento_pruebas,
        )
        _append_text_fragment(fragments, "Sentido de la decision", sentido_decision)
        _append_date_fragment(
            fragments,
            "Fecha notificacion decision",
            fecha_notificacion_decision,
        )
        _append_date_fragment(
            fragments,
            "Fecha presentacion recursos",
            fecha_presentacion_recursos,
        )
        _append_date_fragment(
            fragments,
            "Fecha auto resuelve recurso de reposicion",
            fecha_reposicion,
        )
        _append_text_fragment(
            fragments,
            "Sentido auto resuelve recurso reposicion",
            sentido_reposicion,
        )
        _append_date_fragment(
            fragments,
            "Fecha auto resuelve recurso de apelacion",
            fecha_apelacion,
        )
        _append_text_fragment(
            fragments,
            "Sentido auto resuelve recurso apelacion",
            sentido_apelacion,
        )
        _append_date_fragment(fragments, "Fecha ejecutoria", fecha_ejecutoria)
        _append_decimal_fragment(fragments, "Valor recaudado", valor_recaudado)
        _append_date_fragment(fragments, "Fecha de archivo por pago", fecha_archivo_pago)
        _append_date_fragment(
            fragments,
            "Fecha traslado a jurisdiccion",
            fecha_traslado_jurisdiccion,
        )
        _append_text_fragment(
            fragments,
            "Estado del proceso al final del periodo",
            estado,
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
            select(TipoProceso).where(func.lower(TipoProceso.nombre).like("%pasf%"))
        )
        if tipo_proceso is None:
            raise ConfigurationError("No se encontro un tipo de proceso para PASF.")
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


def parse_decimal_value(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return Decimal(int(value))
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    if isinstance(value, str):
        normalized = normalize_text(value)
        if not normalized:
            return None
        cleaned = (
            normalized.replace("\xa0", "")
            .replace("COP", "")
            .replace("$", "")
            .replace(" ", "")
            .strip()
        )
        if not cleaned:
            return None
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned:
            parts = cleaned.split(",")
            if len(parts[-1]) in {1, 2}:
                cleaned = "".join(parts[:-1]).replace(".", "") + "." + parts[-1]
            else:
                cleaned = cleaned.replace(",", "")
        elif cleaned.count(".") > 1:
            cleaned = cleaned.replace(".", "")
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            return None
    return None


def _append_date_fragment(fragments: list[str], label: str, value: date | None) -> None:
    if value is not None:
        fragments.append(f"{label}: {value.isoformat()}")


def _append_text_fragment(fragments: list[str], label: str, value: Any) -> None:
    normalized = normalize_text(value)
    if not normalized:
        return
    lowered = normalized.lower()
    if lowered in {"0", "0.0", "0.00", "''"}:
        return
    fragments.append(f"{label}: {normalized}")


def _append_decimal_fragment(fragments: list[str], label: str, value: Decimal | None) -> None:
    if value is None or value == 0:
        return
    fragments.append(f"{label}: {value}")
