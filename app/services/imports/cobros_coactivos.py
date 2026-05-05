from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    CobroCoactivo,
    EntidadAfectada,
    EstadoProceso,
    HistorialCambio,
    Observacion,
    Proceso,
    TipoProceso,
)
from app.schemas.imports import (
    CobroCoactivoCommitResponse,
    CobroCoactivoPreviewRow,
    CobroCoactivoValidationResponse,
    ImportIssue,
)
from app.services.imports.base import is_blankish, load_first_sheet, normalize_text, parse_excel_date
from app.services.imports.hallazgos import ConfigurationError, ImportValidationError


HEADER_EXPECTATIONS = {
    (1, 2): "No. Proceso jurisdicción coactiva",
    (1, 3): "No. Proceso del que proviene el título ejecutivo",
    (1, 5): "Fecha recibo del título ejecutivo",
    (1, 15): "Mandamiento de pago",
    (1, 42): "Terminación del proceso",
    (1, 44): "Estado del proceso al final del periodo rendido",
    (1, 46): "Observaciones",
    (2, 7): "Descripción",
    (2, 10): "Nombre",
    (2, 15): "Fecha emisión",
    (2, 26): "Fecha",
    (2, 29): "Fecha",
    (2, 35): "Capital",
    (2, 38): "Capital acumulado",
    (3, 19): "Tipo",
    (3, 20): "Fecha",
    (3, 22): "Fecha decisión",
}


@dataclass(slots=True)
class CobroCoactivoRow:
    row_number: int
    numero_expediente: str
    numero_proceso_origen: str | None
    tipo_proceso_origen: str | None
    entidad_afectada: str
    fecha_hecho: date | None
    fecha_inicio: date | None
    fecha_mandamiento_pago: date | None
    fecha_notificacion: date | None
    fecha_excepciones: date | None
    fecha_resolucion: date | None
    valor_total: Decimal | None
    valor_recaudado: Decimal | None
    estado: str | None
    fecha_observacion: date | None
    observaciones: str | None


class CobrosCoactivosImportService:
    tipo_proceso_codes = ("COBRO_COACTIVO", "COBRO_COACTIVOS")
    default_estado_codes = ("EN_TRAMITE", "ACTIVO", "ABIERTO")
    default_estado_names = ("En tramite", "En trámite", "Activo", "Abierto")

    def validate(self, filename: str, file_content: bytes) -> CobroCoactivoValidationResponse:
        rows, errors = self._extract_rows(file_content=file_content)
        preview = [
            CobroCoactivoPreviewRow(
                row_number=row.row_number,
                numero_expediente=row.numero_expediente,
                numero_proceso_origen=row.numero_proceso_origen,
                entidad_afectada=row.entidad_afectada,
                fecha_hecho=row.fecha_hecho,
                fecha_inicio=row.fecha_inicio,
                fecha_mandamiento_pago=row.fecha_mandamiento_pago,
                fecha_notificacion=row.fecha_notificacion,
                fecha_excepciones=row.fecha_excepciones,
                fecha_resolucion=row.fecha_resolucion,
                valor_total=row.valor_total,
                valor_recaudado=row.valor_recaudado,
                estado=row.estado,
                observaciones=row.observaciones,
            )
            for row in rows[:25]
        ]
        return CobroCoactivoValidationResponse(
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
    ) -> CobroCoactivoCommitResponse:
        validation = self.validate(filename=filename, file_content=file_content)
        if validation.error_count:
            raise ImportValidationError(validation)

        rows, _ = self._extract_rows(file_content=file_content)
        tipo_proceso = self._resolve_tipo_proceso(db)
        estado = self._resolve_default_estado(db)

        created_entities = 0
        created_processes = 0
        updated_processes = 0
        created_cobros_coactivos = 0
        updated_cobros_coactivos = 0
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
                        numero_expediente_relacionado=row.numero_proceso_origen,
                        entidad_afectada_id=entidad.id,
                        fecha_hecho=row.fecha_hecho,
                        fecha_inicio=row.fecha_inicio,
                        observaciones=row.observaciones,
                    )
                    db.add(proceso)
                    db.flush()
                    created_processes += 1
                else:
                    updated_processes += 1
                    proceso.numero_expediente_relacionado = (
                        row.numero_proceso_origen or proceso.numero_expediente_relacionado
                    )
                    proceso.entidad_afectada_id = entidad.id
                    proceso.fecha_hecho = row.fecha_hecho or proceso.fecha_hecho
                    proceso.fecha_inicio = row.fecha_inicio or proceso.fecha_inicio
                    if row.observaciones and (overwrite_observations or not proceso.observaciones):
                        proceso.observaciones = row.observaciones

                detalle = db.get(CobroCoactivo, proceso.id)
                if detalle is None:
                    detalle = CobroCoactivo(
                        proceso_id=proceso.id,
                        numero_proceso=row.numero_proceso_origen,
                        fecha_mandamiento_pago=row.fecha_mandamiento_pago,
                        fecha_notificacion=row.fecha_notificacion,
                        fecha_excepciones=row.fecha_excepciones,
                        fecha_resolucion=row.fecha_resolucion,
                        valor_total=row.valor_total,
                        valor_recaudado=row.valor_recaudado,
                        estado=row.estado,
                    )
                    db.add(detalle)
                    created_cobros_coactivos += 1
                else:
                    detalle.numero_proceso = row.numero_proceso_origen
                    detalle.fecha_mandamiento_pago = row.fecha_mandamiento_pago
                    detalle.fecha_notificacion = row.fecha_notificacion
                    detalle.fecha_excepciones = row.fecha_excepciones
                    detalle.fecha_resolucion = row.fecha_resolucion
                    detalle.valor_total = row.valor_total
                    detalle.valor_recaudado = row.valor_recaudado
                    detalle.estado = row.estado
                    updated_cobros_coactivos += 1

                if row.observaciones:
                    db.add(
                        Observacion(
                            proceso_id=proceso.id,
                            modulo="cobros_coactivos",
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
                        tabla_afectada="cobros_coactivos",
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

        return CobroCoactivoCommitResponse(
            filename=filename,
            processed_rows=len(rows),
            created_entities=created_entities,
            created_processes=created_processes,
            updated_processes=updated_processes,
            created_cobros_coactivos=created_cobros_coactivos,
            updated_cobros_coactivos=updated_cobros_coactivos,
            created_observations=created_observations,
        )

    def _extract_rows(self, file_content: bytes) -> tuple[list[CobroCoactivoRow], list[ImportIssue]]:
        worksheet = load_first_sheet(file_content)
        errors = self._validate_headers(worksheet)
        if errors:
            return [], errors

        rows: list[CobroCoactivoRow] = []
        issues: list[ImportIssue] = []

        for excel_row_number, values in enumerate(
            worksheet.iter_rows(min_row=4, values_only=True),
            start=4,
        ):
            if self._row_is_empty(values):
                continue

            row_errors: list[ImportIssue] = []
            numero_expediente = self._cell(values, 2)
            numero_proceso_origen = self._cell(values, 3)
            tipo_proceso_origen = self._cell(values, 4)
            entidad_afectada = self._cell(values, 12)

            if not numero_expediente and not entidad_afectada:
                continue

            if not numero_expediente:
                row_errors.append(
                    ImportIssue(
                        row_number=excel_row_number,
                        field="No. Proceso jurisdicción coactiva",
                        message="El numero de proceso coactivo es obligatorio.",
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

            fecha_recibo_titulo_raw = self._cell(values, 5, normalize=False)
            fecha_avoca_raw = self._cell(values, 6, normalize=False)
            titulo_descripcion = self._cell(values, 7)
            titulo_fecha_raw = self._cell(values, 8, normalize=False)
            titulo_cuantia_raw = self._cell(values, 9, normalize=False)
            ejecutado_nombre = self._cell(values, 10)
            ejecutado_cargo = self._cell(values, 11)
            cobro_persuasivo_raw = self._cell(values, 13, normalize=False)
            fecha_liquidacion_raw = self._cell(values, 14, normalize=False)
            fecha_mandamiento_raw = self._cell(values, 15, normalize=False)
            fecha_notificacion_raw = self._cell(values, 16, normalize=False)
            fecha_investigacion_bienes_raw = self._cell(values, 17, normalize=False)
            fecha_excepciones_raw = self._cell(values, 18, normalize=False)
            decision_excepciones_tipo = self._cell(values, 19)
            decision_excepciones_fecha_raw = self._cell(values, 20, normalize=False)
            recurso_reposicion_presentacion_raw = self._cell(values, 21, normalize=False)
            recurso_reposicion_decision_raw = self._cell(values, 22, normalize=False)
            recurso_reposicion_tipo = self._cell(values, 23)
            medida_cautelar_1 = self._cell(values, 24)
            medida_cautelar_2 = self._cell(values, 25)
            acuerdo_pago_fecha_raw = self._cell(values, 26, normalize=False)
            acuerdo_pago_garantia = self._cell(values, 27)
            acuerdo_pago_valor_raw = self._cell(values, 28, normalize=False)
            pagos_fecha_raw = self._cell(values, 29, normalize=False)
            pagos_valor_raw = self._cell(values, 30, normalize=False)
            remate_fecha_raw = self._cell(values, 31, normalize=False)
            remate_valor_raw = self._cell(values, 32, normalize=False)
            garantias_fecha_raw = self._cell(values, 33, normalize=False)
            garantias_valor_raw = self._cell(values, 34, normalize=False)
            valor_vigencia_capital_raw = self._cell(values, 35, normalize=False)
            valor_vigencia_interes_raw = self._cell(values, 36, normalize=False)
            valor_vigencia_total_raw = self._cell(values, 37, normalize=False)
            valor_acumulado_capital_raw = self._cell(values, 38, normalize=False)
            valor_acumulado_interes_raw = self._cell(values, 39, normalize=False)
            valor_acumulado_total_raw = self._cell(values, 40, normalize=False)
            saldo_actualizado_raw = self._cell(values, 41, normalize=False)
            terminacion_proceso_raw = self._cell(values, 42, normalize=False)
            terminacion_fecha_raw = self._cell(values, 43, normalize=False)
            estado = self._cell(values, 44)
            fecha_observacion_raw = self._cell(values, 45, normalize=False)
            observaciones_raw = self._cell(values, 46)

            fecha_recibo_titulo = parse_excel_date(fecha_recibo_titulo_raw)
            fecha_avoca = parse_excel_date(fecha_avoca_raw)
            titulo_fecha = parse_excel_date(titulo_fecha_raw)
            cobro_persuasivo = parse_excel_date(cobro_persuasivo_raw)
            fecha_liquidacion = parse_excel_date(fecha_liquidacion_raw)
            fecha_mandamiento = parse_excel_date(fecha_mandamiento_raw)
            fecha_notificacion = parse_excel_date(fecha_notificacion_raw)
            fecha_investigacion_bienes = parse_excel_date(fecha_investigacion_bienes_raw)
            fecha_excepciones = parse_excel_date(fecha_excepciones_raw)
            decision_excepciones_fecha = parse_excel_date(decision_excepciones_fecha_raw)
            recurso_reposicion_presentacion = parse_excel_date(
                recurso_reposicion_presentacion_raw
            )
            recurso_reposicion_decision = parse_excel_date(recurso_reposicion_decision_raw)
            acuerdo_pago_fecha = parse_excel_date(acuerdo_pago_fecha_raw)
            pagos_fecha = parse_excel_date(pagos_fecha_raw)
            remate_fecha = parse_excel_date(remate_fecha_raw)
            garantias_fecha = parse_excel_date(garantias_fecha_raw)
            terminacion_fecha = parse_excel_date(terminacion_fecha_raw)
            fecha_observacion = parse_excel_date(fecha_observacion_raw)

            for field_name, raw_value, parsed_value in (
                ("Fecha recibo del título ejecutivo", fecha_recibo_titulo_raw, fecha_recibo_titulo),
                ("Fecha en que avoca conocimiento", fecha_avoca_raw, fecha_avoca),
                ("Título ejecutivo Fecha", titulo_fecha_raw, titulo_fecha),
                ("Cobro persuasivo Fecha de inicio", cobro_persuasivo_raw, cobro_persuasivo),
                ("Fecha última liquidación del crédito", fecha_liquidacion_raw, fecha_liquidacion),
                ("Mandamiento de pago Fecha emisión", fecha_mandamiento_raw, fecha_mandamiento),
                ("Mandamiento de pago Fecha notificación", fecha_notificacion_raw, fecha_notificacion),
                (
                    "Mandamiento de pago Fecha última investigación de bienes",
                    fecha_investigacion_bienes_raw,
                    fecha_investigacion_bienes,
                ),
                ("Excepciones Fecha presentación", fecha_excepciones_raw, fecha_excepciones),
                (
                    "Excepciones Decisión Fecha",
                    decision_excepciones_fecha_raw,
                    decision_excepciones_fecha,
                ),
                (
                    "Excepciones Recurso reposición Fecha presentación",
                    recurso_reposicion_presentacion_raw,
                    recurso_reposicion_presentacion,
                ),
                (
                    "Excepciones Recurso reposición Fecha decisión",
                    recurso_reposicion_decision_raw,
                    recurso_reposicion_decision,
                ),
                ("Acuerdo de pago Fecha", acuerdo_pago_fecha_raw, acuerdo_pago_fecha),
                ("Pagos efectuados Fecha", pagos_fecha_raw, pagos_fecha),
                ("Remate de bienes Fecha", remate_fecha_raw, remate_fecha),
                ("Ejecución de garantías Fecha", garantias_fecha_raw, garantias_fecha),
                ("Fecha observaciones", fecha_observacion_raw, fecha_observacion),
                ("Terminación del proceso Fecha", terminacion_fecha_raw, terminacion_fecha),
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
                issues.extend(row_errors)
                continue

            valor_titulo = parse_decimal_value(titulo_cuantia_raw)
            valor_vigencia_total = parse_decimal_value(valor_vigencia_total_raw)
            valor_acumulado_total = parse_decimal_value(valor_acumulado_total_raw)
            valor_total = parse_decimal_value(saldo_actualizado_raw) or valor_titulo
            valor_recaudado = valor_acumulado_total or valor_vigencia_total

            fecha_resolucion = (
                decision_excepciones_fecha
                or recurso_reposicion_decision
                or terminacion_fecha
            )

            observaciones = self._build_observaciones(
                tipo_proceso_origen=tipo_proceso_origen,
                fecha_recibo_titulo=fecha_recibo_titulo,
                fecha_avoca=fecha_avoca,
                titulo_descripcion=titulo_descripcion,
                titulo_fecha=titulo_fecha,
                valor_titulo=valor_titulo,
                ejecutado_nombre=ejecutado_nombre,
                ejecutado_cargo=ejecutado_cargo,
                cobro_persuasivo=cobro_persuasivo,
                fecha_liquidacion=fecha_liquidacion,
                fecha_investigacion_bienes=fecha_investigacion_bienes,
                decision_excepciones_tipo=decision_excepciones_tipo,
                decision_excepciones_fecha=decision_excepciones_fecha,
                recurso_reposicion_presentacion=recurso_reposicion_presentacion,
                recurso_reposicion_decision=recurso_reposicion_decision,
                recurso_reposicion_tipo=recurso_reposicion_tipo,
                medida_cautelar_1=medida_cautelar_1,
                medida_cautelar_2=medida_cautelar_2,
                acuerdo_pago_fecha=acuerdo_pago_fecha,
                acuerdo_pago_garantia=acuerdo_pago_garantia,
                acuerdo_pago_valor=parse_decimal_value(acuerdo_pago_valor_raw),
                pagos_fecha=pagos_fecha,
                pagos_valor=parse_decimal_value(pagos_valor_raw),
                remate_fecha=remate_fecha,
                remate_valor=parse_decimal_value(remate_valor_raw),
                garantias_fecha=garantias_fecha,
                garantias_valor=parse_decimal_value(garantias_valor_raw),
                valor_vigencia_capital=parse_decimal_value(valor_vigencia_capital_raw),
                valor_vigencia_interes=parse_decimal_value(valor_vigencia_interes_raw),
                valor_vigencia_total=valor_vigencia_total,
                valor_acumulado_capital=parse_decimal_value(valor_acumulado_capital_raw),
                valor_acumulado_interes=parse_decimal_value(valor_acumulado_interes_raw),
                valor_acumulado_total=valor_acumulado_total,
                saldo_actualizado=parse_decimal_value(saldo_actualizado_raw),
                terminacion_proceso=terminacion_proceso_raw,
                terminacion_fecha=terminacion_fecha,
                estado=estado,
                observaciones=observaciones_raw,
            )

            rows.append(
                CobroCoactivoRow(
                    row_number=excel_row_number,
                    numero_expediente=numero_expediente,
                    numero_proceso_origen=numero_proceso_origen,
                    tipo_proceso_origen=tipo_proceso_origen,
                    entidad_afectada=entidad_afectada,
                    fecha_hecho=titulo_fecha,
                    fecha_inicio=fecha_avoca or fecha_recibo_titulo,
                    fecha_mandamiento_pago=fecha_mandamiento,
                    fecha_notificacion=fecha_notificacion,
                    fecha_excepciones=fecha_excepciones,
                    fecha_resolucion=fecha_resolucion,
                    valor_total=valor_total,
                    valor_recaudado=valor_recaudado,
                    estado=estado,
                    fecha_observacion=fecha_observacion,
                    observaciones=observaciones,
                )
            )

        return rows, issues

    @staticmethod
    def _build_observaciones(
        *,
        tipo_proceso_origen: str | None,
        fecha_recibo_titulo: date | None,
        fecha_avoca: date | None,
        titulo_descripcion: str | None,
        titulo_fecha: date | None,
        valor_titulo: Decimal | None,
        ejecutado_nombre: str | None,
        ejecutado_cargo: str | None,
        cobro_persuasivo: date | None,
        fecha_liquidacion: date | None,
        fecha_investigacion_bienes: date | None,
        decision_excepciones_tipo: str | None,
        decision_excepciones_fecha: date | None,
        recurso_reposicion_presentacion: date | None,
        recurso_reposicion_decision: date | None,
        recurso_reposicion_tipo: str | None,
        medida_cautelar_1: str | None,
        medida_cautelar_2: str | None,
        acuerdo_pago_fecha: date | None,
        acuerdo_pago_garantia: str | None,
        acuerdo_pago_valor: Decimal | None,
        pagos_fecha: date | None,
        pagos_valor: Decimal | None,
        remate_fecha: date | None,
        remate_valor: Decimal | None,
        garantias_fecha: date | None,
        garantias_valor: Decimal | None,
        valor_vigencia_capital: Decimal | None,
        valor_vigencia_interes: Decimal | None,
        valor_vigencia_total: Decimal | None,
        valor_acumulado_capital: Decimal | None,
        valor_acumulado_interes: Decimal | None,
        valor_acumulado_total: Decimal | None,
        saldo_actualizado: Decimal | None,
        terminacion_proceso: Any,
        terminacion_fecha: date | None,
        estado: str | None,
        observaciones: str | None,
    ) -> str | None:
        fragments: list[str] = []
        _append_text_fragment(fragments, "Tipo de proceso origen", tipo_proceso_origen)
        _append_date_fragment(fragments, "Fecha recibo del titulo ejecutivo", fecha_recibo_titulo)
        _append_date_fragment(fragments, "Fecha en que avoca conocimiento", fecha_avoca)
        _append_text_fragment(fragments, "Titulo ejecutivo", titulo_descripcion)
        _append_date_fragment(fragments, "Fecha del titulo ejecutivo", titulo_fecha)
        _append_decimal_fragment(fragments, "Cuantia del titulo ejecutivo", valor_titulo)
        _append_text_fragment(fragments, "Ejecutado", ejecutado_nombre)
        _append_text_fragment(fragments, "Cargo ejecutado", ejecutado_cargo)
        _append_date_fragment(fragments, "Cobro persuasivo fecha de inicio", cobro_persuasivo)
        _append_date_fragment(
            fragments,
            "Fecha ultima liquidacion del credito",
            fecha_liquidacion,
        )
        _append_date_fragment(
            fragments,
            "Fecha ultima investigacion de bienes",
            fecha_investigacion_bienes,
        )
        _append_text_fragment(
            fragments,
            "Decision excepciones tipo",
            decision_excepciones_tipo,
        )
        _append_date_fragment(
            fragments,
            "Decision excepciones fecha",
            decision_excepciones_fecha,
        )
        _append_date_fragment(
            fragments,
            "Recurso reposicion fecha presentacion",
            recurso_reposicion_presentacion,
        )
        _append_date_fragment(
            fragments,
            "Recurso reposicion fecha decision",
            recurso_reposicion_decision,
        )
        _append_text_fragment(
            fragments,
            "Recurso reposicion tipo decision",
            recurso_reposicion_tipo,
        )
        _append_text_fragment(
            fragments,
            "Medidas cautelares registradas o inscritas 1",
            medida_cautelar_1,
        )
        _append_text_fragment(
            fragments,
            "Medidas cautelares registradas o inscritas 2",
            medida_cautelar_2,
        )
        _append_date_fragment(fragments, "Acuerdo de pago fecha", acuerdo_pago_fecha)
        _append_text_fragment(fragments, "Acuerdo de pago garantia", acuerdo_pago_garantia)
        _append_decimal_fragment(fragments, "Acuerdo de pago valor recaudado", acuerdo_pago_valor)
        _append_date_fragment(fragments, "Pagos efectuados fecha", pagos_fecha)
        _append_decimal_fragment(fragments, "Pagos efectuados valor", pagos_valor)
        _append_date_fragment(fragments, "Remate de bienes fecha", remate_fecha)
        _append_decimal_fragment(fragments, "Remate de bienes valor", remate_valor)
        _append_date_fragment(fragments, "Ejecucion de garantias fecha", garantias_fecha)
        _append_decimal_fragment(fragments, "Ejecucion de garantias valor", garantias_valor)
        _append_decimal_fragment(
            fragments,
            "Valor recaudado vigencia capital",
            valor_vigencia_capital,
        )
        _append_decimal_fragment(
            fragments,
            "Valor recaudado vigencia interes",
            valor_vigencia_interes,
        )
        _append_decimal_fragment(
            fragments,
            "Valor recaudado vigencia total",
            valor_vigencia_total,
        )
        _append_decimal_fragment(
            fragments,
            "Valor recaudado acumulado capital",
            valor_acumulado_capital,
        )
        _append_decimal_fragment(
            fragments,
            "Valor recaudado acumulado interes",
            valor_acumulado_interes,
        )
        _append_decimal_fragment(
            fragments,
            "Valor recaudado acumulado total",
            valor_acumulado_total,
        )
        _append_decimal_fragment(fragments, "Saldo actualizado", saldo_actualizado)
        _append_text_fragment(fragments, "Terminacion del proceso", terminacion_proceso)
        _append_date_fragment(fragments, "Fecha de terminacion del proceso", terminacion_fecha)
        _append_text_fragment(fragments, "Estado del proceso al final del periodo", estado)
        if observaciones:
            fragments.append(observaciones)

        if not fragments:
            return None
        return " | ".join(fragments)

    def _validate_headers(self, worksheet: Any) -> list[ImportIssue]:
        errors: list[ImportIssue] = []
        for (row_number, column_number), expected in HEADER_EXPECTATIONS.items():
            value = worksheet.cell(row=row_number, column=column_number).value
            if normalize_text(value) != normalize_text(expected):
                errors.append(
                    ImportIssue(
                        row_number=row_number,
                        field=f"R{row_number}C{column_number}",
                        message=(
                            f"Se esperaba '{expected}' en el encabezado y se encontro "
                            f"'{normalize_text(value) or 'vacio'}'."
                        ),
                    )
                )
        return errors

    @staticmethod
    def _row_is_empty(values: tuple[object, ...]) -> bool:
        return all(is_blankish(value) for value in values)

    @staticmethod
    def _cell(values: tuple[object, ...], column_number: int, *, normalize: bool = True) -> object:
        index = column_number - 1
        if index >= len(values):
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
            select(TipoProceso).where(func.lower(TipoProceso.nombre).like("%coactivo%"))
        )
        if tipo_proceso is None:
            raise ConfigurationError("No se encontro un tipo de proceso para Cobro Coactivo.")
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
    if lowered in {"0", "0.0", "0.00", "ninguno", "''"}:
        return
    fragments.append(f"{label}: {normalized}")


def _append_decimal_fragment(fragments: list[str], label: str, value: Decimal | None) -> None:
    if value is None or value == 0:
        return
    fragments.append(f"{label}: {value}")
