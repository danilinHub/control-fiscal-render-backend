from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Proceso
from app.schemas.alerts import ProcessAlertItem, ProcessAlertsResponse, ProcessAlertSummary


settings = get_settings()

CLOSED_PROCESS_CODES = {"ARCHIVADO", "CERRADO", "FINALIZADO", "TERMINADO"}
CLOSED_PROCESS_NAMES = {"archivado", "cerrado", "finalizado", "terminado"}
CLOSED_STAGE_STATES = {"CERRADA", "CERRADO", "FINALIZADA", "FINALIZADO", "VENCIDA"}


@dataclass(slots=True)
class AlertCandidate:
    alert_key: str
    proceso_id: int
    etapa_proceso_id: int | None
    numero_expediente: str
    tipo_proceso_codigo: str
    tipo_proceso_nombre: str
    estado_proceso_codigo: str | None
    estado_proceso_nombre: str | None
    entidad_afectada: str | None
    responsable_id: int | None
    source: str
    source_label: str
    stage_name: str | None
    due_date: date
    days_remaining: int
    severity: str


class ProcessAlertsService:
    def list_process_alert_candidates(
        self,
        db: Session,
        *,
        window_days: int | None = None,
        critical_days: int | None = None,
        include_overdue: bool = True,
    ) -> list[AlertCandidate]:
        return self._collect_candidates(
            db=db,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
        )

    def list_process_alert_items(
        self,
        db: Session,
        *,
        window_days: int | None = None,
        critical_days: int | None = None,
        include_overdue: bool = True,
    ) -> list[ProcessAlertItem]:
        candidates = self._collect_candidates(
            db=db,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
        )
        return [self._to_schema_item(candidate) for candidate in candidates]

    def build_process_alerts(
        self,
        db: Session,
        *,
        window_days: int | None = None,
        critical_days: int | None = None,
        limit: int | None = None,
        include_overdue: bool = True,
    ) -> ProcessAlertsResponse:
        window_days = window_days or settings.alert_warning_days
        critical_days = critical_days if critical_days is not None else settings.alert_critical_days
        limit = limit or settings.alert_default_limit
        all_items = self.list_process_alert_items(
            db=db,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
        )
        summary = self._build_summary(all_items)

        return ProcessAlertsResponse(
            generated_at=datetime.now(),
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
            summary=summary,
            items=all_items[:limit],
        )

    def _collect_candidates(
        self,
        *,
        db: Session,
        window_days: int | None = None,
        critical_days: int | None = None,
        include_overdue: bool = True,
    ) -> list[AlertCandidate]:
        window_days = window_days or settings.alert_warning_days
        critical_days = critical_days if critical_days is not None else settings.alert_critical_days
        today = date.today()

        processes = db.scalars(
            select(Proceso).options(
                selectinload(Proceso.tipo_proceso),
                selectinload(Proceso.estado_proceso),
                selectinload(Proceso.entidad_afectada),
                selectinload(Proceso.responsable),
                selectinload(Proceso.etapas),
                selectinload(Proceso.hallazgo),
                selectinload(Proceso.indagacion_preliminar),
                selectinload(Proceso.prf_ordinario),
                selectinload(Proceso.prf_verbal),
                selectinload(Proceso.cobro_coactivo),
                selectinload(Proceso.pasf),
            )
        ).all()

        candidates: list[AlertCandidate] = []
        for process in processes:
            if process.eliminado:
                continue
            if self._is_closed_process(process):
                continue

            candidates.extend(
                self._collect_alerts_for_process(
                    process=process,
                    today=today,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=include_overdue,
                )
            )

        candidates.sort(key=self._sort_key)
        return candidates

    def _collect_alerts_for_process(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        alerts: list[AlertCandidate] = []
        alerts.extend(
            self._build_process_date_alerts(
                process=process,
                field_name="fecha_caducidad",
                label="Caducidad del proceso",
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        )
        alerts.extend(
            self._build_process_date_alerts(
                process=process,
                field_name="fecha_prescripcion",
                label="Riesgo de prescripción",
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        )
        alerts.extend(
            self._collect_module_specific_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        )

        for stage in process.etapas:
            if stage.fecha_limite is None or self._is_closed_stage(stage.estado):
                continue
            candidate = self._build_alert_candidate(
                process=process,
                due_date=stage.fecha_limite,
                source="etapa_proceso",
                source_label=f"Vencimiento de etapa: {stage.nombre_etapa or 'Sin nombre'}",
                stage_name=stage.nombre_etapa,
                etapa_proceso_id=stage.id,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
            if candidate is not None:
                alerts.append(candidate)

        return alerts

    def _collect_module_specific_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        tipo_codigo = (process.tipo_proceso.codigo or "").strip().upper()
        if tipo_codigo == "HALLAZGO":
            return self._collect_hallazgo_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        if tipo_codigo == "IP":
            return self._collect_indagacion_preliminar_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        if tipo_codigo == "PRF_ORDINARIO":
            return self._collect_prf_ordinario_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        if tipo_codigo == "PRF_VERBAL":
            return self._collect_prf_verbal_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        if tipo_codigo == "COBRO_COACTIVO":
            return self._collect_cobro_coactivo_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        if tipo_codigo == "PASF":
            return self._collect_pasf_alerts(
                process=process,
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
            )
        return []

    def _collect_hallazgo_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        hallazgo = process.hallazgo
        if hallazgo is None or process.fecha_inicio is None:
            return []
        if any(
            (
                hallazgo.archivo,
                hallazgo.devolucion_a_auditor,
                hallazgo.apertura_ip,
                hallazgo.apertura_prf,
            )
        ):
            return []

        due_date = self._add_business_days(process.fecha_inicio, 20)
        candidate = self._build_alert_candidate(
            process=process,
            due_date=due_date,
            source="hallazgo_analisis",
            source_label="Analisis de hallazgo (20 dias habiles)",
            stage_name="Hallazgos",
            etapa_proceso_id=None,
            today=today,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
            allow_overdue=True,
        )
        return [candidate] if candidate is not None else []

    def _collect_indagacion_preliminar_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        indagacion = process.indagacion_preliminar
        if indagacion is None:
            return []

        alerts: list[AlertCandidate] = []
        alerts.extend(
            self._build_detail_date_alerts(
                process=process,
                due_date=indagacion.fecha_practica_pruebas,
                source="indagacion_pruebas",
                source_label="Practica de pruebas IP",
                stage_name="Indagacion preliminar",
                today=today,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=include_overdue,
                allow_overdue=False,
            )
        )
        if indagacion.fecha_decision is None:
            alerts.extend(
                self._build_detail_date_alerts(
                    process=process,
                    due_date=indagacion.fecha_limite_decision_ip,
                    source="indagacion_decision",
                    source_label="Vencimiento de decision IP",
                    stage_name="Indagacion preliminar",
                    today=today,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=include_overdue,
                    allow_overdue=True,
                )
            )
        return alerts

    def _collect_prf_ordinario_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        prf = process.prf_ordinario
        if prf is None:
            return []

        alerts: list[AlertCandidate] = []
        specs = [
            ("fecha_notificacion", "prf_ordinario_notificacion", "Notificacion PRF ordinario"),
            ("fecha_imputacion", "prf_ordinario_imputacion", "Imputacion de cargos"),
            ("fecha_pruebas", "prf_ordinario_pruebas", "Vencimiento de pruebas"),
            ("fecha_descargos", "prf_ordinario_descargos", "Descargos"),
            ("fecha_alegatos", "prf_ordinario_alegatos", "Alegatos"),
            ("fecha_recursos", "prf_ordinario_recursos", "Recursos"),
            ("fecha_decision", "prf_ordinario_decision", "Decision PRF ordinario"),
        ]
        for field_name, source, label in specs:
            alerts.extend(
                self._build_detail_date_alerts(
                    process=process,
                    due_date=getattr(prf, field_name),
                    source=source,
                    source_label=label,
                    stage_name="PRF ordinario",
                    today=today,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=include_overdue,
                )
            )
        return alerts

    def _collect_prf_verbal_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        prf = process.prf_verbal
        if prf is None:
            return []

        alerts: list[AlertCandidate] = []
        specs = [
            ("fecha_notificacion", "prf_verbal_notificacion", "Notificacion PRF verbal"),
            ("fecha_audiencia", "prf_verbal_audiencia", "Audiencia"),
            ("fecha_pruebas", "prf_verbal_pruebas", "Vencimiento de pruebas"),
            ("fecha_fallo", "prf_verbal_fallo", "Fallo"),
        ]
        for field_name, source, label in specs:
            alerts.extend(
                self._build_detail_date_alerts(
                    process=process,
                    due_date=getattr(prf, field_name),
                    source=source,
                    source_label=label,
                    stage_name="PRF verbal",
                    today=today,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=include_overdue,
                )
            )
        return alerts

    def _collect_cobro_coactivo_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        cobro = process.cobro_coactivo
        if cobro is None:
            return []

        alerts: list[AlertCandidate] = []
        specs = [
            ("fecha_notificacion", "cobro_notificacion", "Notificacion de cobro coactivo"),
            ("fecha_excepciones", "cobro_excepciones", "Excepciones"),
            ("fecha_resolucion", "cobro_resolucion", "Resolucion"),
        ]
        for field_name, source, label in specs:
            alerts.extend(
                self._build_detail_date_alerts(
                    process=process,
                    due_date=getattr(cobro, field_name),
                    source=source,
                    source_label=label,
                    stage_name="Cobro coactivo",
                    today=today,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=include_overdue,
                )
            )
        return alerts

    def _collect_pasf_alerts(
        self,
        *,
        process: Proceso,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        pasf = process.pasf
        if pasf is None:
            return []

        alerts: list[AlertCandidate] = []
        specs = [
            ("fecha_pruebas", "pasf_pruebas", "Practica de pruebas PASF"),
            ("fecha_alegatos", "pasf_alegatos", "Alegatos PASF"),
            ("fecha_decision", "pasf_decision", "Decision PASF"),
        ]
        for field_name, source, label in specs:
            alerts.extend(
                self._build_detail_date_alerts(
                    process=process,
                    due_date=getattr(pasf, field_name),
                    source=source,
                    source_label=label,
                    stage_name="PASF",
                    today=today,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=include_overdue,
                )
            )
        return alerts

    def _build_detail_date_alerts(
        self,
        *,
        process: Proceso,
        due_date: date | None,
        source: str,
        source_label: str,
        stage_name: str,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
        allow_overdue: bool = False,
    ) -> list[AlertCandidate]:
        if due_date is None:
            return []
        candidate = self._build_alert_candidate(
            process=process,
            due_date=due_date,
            source=source,
            source_label=source_label,
            stage_name=stage_name,
            etapa_proceso_id=None,
            today=today,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
            allow_overdue=allow_overdue,
        )
        return [candidate] if candidate is not None else []

    def _build_process_date_alerts(
        self,
        *,
        process: Proceso,
        field_name: str,
        label: str,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
    ) -> list[AlertCandidate]:
        due_date = getattr(process, field_name)
        if due_date is None:
            return []
        candidate = self._build_alert_candidate(
            process=process,
            due_date=due_date,
            source=field_name,
            source_label=label,
            stage_name=None,
            etapa_proceso_id=None,
            today=today,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
        )
        if candidate is None:
            return []
        return [candidate]

    def _build_alert_candidate(
        self,
        *,
        process: Proceso,
        due_date: date,
        source: str,
        source_label: str,
        stage_name: str | None,
        etapa_proceso_id: int | None,
        today: date,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
        allow_overdue: bool = True,
    ) -> AlertCandidate | None:
        days_remaining = (due_date - today).days
        if days_remaining < 0 and (not include_overdue or not allow_overdue):
            return None
        if days_remaining > window_days:
            return None

        severity = self._resolve_severity(days_remaining, critical_days)
        return AlertCandidate(
            alert_key=f"{source}:{process.id}:{due_date.isoformat()}",
            proceso_id=process.id,
            etapa_proceso_id=etapa_proceso_id,
            numero_expediente=process.numero_expediente,
            tipo_proceso_codigo=process.tipo_proceso.codigo,
            tipo_proceso_nombre=process.tipo_proceso.nombre,
            estado_proceso_codigo=process.estado_proceso.codigo if process.estado_proceso else None,
            estado_proceso_nombre=process.estado_proceso.nombre if process.estado_proceso else None,
            entidad_afectada=process.entidad_afectada.nombre if process.entidad_afectada else None,
            responsable_id=process.responsable_id,
            source=source,
            source_label=source_label,
            stage_name=stage_name,
            due_date=due_date,
            days_remaining=days_remaining,
            severity=severity,
        )

    @staticmethod
    def _resolve_severity(days_remaining: int, critical_days: int) -> str:
        if days_remaining < 0:
            return "vencido"
        if days_remaining == 0:
            return "hoy"
        if days_remaining <= critical_days:
            return "critico"
        return "proximo"

    @staticmethod
    def _severity_rank(severity: str) -> int:
        ranks = {
            "vencido": 0,
            "hoy": 1,
            "critico": 2,
            "proximo": 3,
        }
        return ranks.get(severity, 99)

    def _sort_key(self, candidate: AlertCandidate) -> tuple[int, int, str]:
        return (
            self._severity_rank(candidate.severity),
            candidate.days_remaining,
            candidate.numero_expediente,
        )

    @staticmethod
    def _to_schema_item(candidate: AlertCandidate) -> ProcessAlertItem:
        return ProcessAlertItem(
            alert_key=candidate.alert_key,
            proceso_id=candidate.proceso_id,
            etapa_proceso_id=candidate.etapa_proceso_id,
            numero_expediente=candidate.numero_expediente,
            tipo_proceso_codigo=candidate.tipo_proceso_codigo,
            tipo_proceso_nombre=candidate.tipo_proceso_nombre,
            estado_proceso_codigo=candidate.estado_proceso_codigo,
            estado_proceso_nombre=candidate.estado_proceso_nombre,
            entidad_afectada=candidate.entidad_afectada,
            responsable_id=candidate.responsable_id,
            source=candidate.source,
            source_label=candidate.source_label,
            stage_name=candidate.stage_name,
            due_date=candidate.due_date,
            days_remaining=candidate.days_remaining,
            severity=candidate.severity,
        )

    @staticmethod
    def _build_summary(items: list[ProcessAlertItem]) -> ProcessAlertSummary:
        summary = ProcessAlertSummary(total=len(items))
        for item in items:
            if item.severity == "vencido":
                summary.overdue += 1
            elif item.severity == "hoy":
                summary.due_today += 1
            elif item.severity == "critico":
                summary.critical += 1
            elif item.severity == "proximo":
                summary.upcoming += 1
        return summary

    @staticmethod
    def _is_closed_process(process: Proceso) -> bool:
        if process.estado_proceso is None:
            return False
        codigo = (process.estado_proceso.codigo or "").upper()
        nombre = (process.estado_proceso.nombre or "").strip().lower()
        return codigo in CLOSED_PROCESS_CODES or nombre in CLOSED_PROCESS_NAMES

    @staticmethod
    def _is_closed_stage(state: str | None) -> bool:
        if state is None:
            return False
        return state.strip().upper() in CLOSED_STAGE_STATES

    @staticmethod
    def _add_business_days(start_date: date, business_days: int) -> date:
        current = start_date
        added_days = 0
        while added_days < business_days:
            current += timedelta(days=1)
            if current.weekday() < 5:
                added_days += 1
        return current
