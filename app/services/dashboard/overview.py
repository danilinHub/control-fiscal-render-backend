from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Proceso
from app.schemas.dashboard import DashboardOverview, DashboardResponse, DashboardTypeSummary
from app.services.alerts.process_alerts import ProcessAlertsService


settings = get_settings()


class DashboardOverviewService:
    def __init__(self) -> None:
        self.alerts_service = ProcessAlertsService()

    def build_dashboard_overview(
        self,
        db: Session,
        *,
        window_days: int | None = None,
        critical_days: int | None = None,
        limit: int | None = None,
        include_overdue: bool = False,
        tipo_proceso: str | None = None,
    ) -> DashboardResponse:
        window_days = window_days or settings.alert_warning_days
        critical_days = critical_days if critical_days is not None else settings.alert_critical_days
        limit = limit or settings.alert_default_limit
        selected_tipo_proceso = self._normalize_tipo(tipo_proceso)

        processes = db.scalars(
            select(Proceso).options(
                selectinload(Proceso.tipo_proceso),
                selectinload(Proceso.estado_proceso),
                selectinload(Proceso.entidad_afectada),
            )
        ).all()

        if selected_tipo_proceso:
            processes = [
                process
                for process in processes
                if (process.tipo_proceso.codigo or "").strip().upper() == selected_tipo_proceso
            ]

        active_processes = [
            process
            for process in processes
            if not self.alerts_service._is_closed_process(process)
        ]

        active_alerts = self._filter_items_by_type(
            self.alerts_service.list_process_alert_items(
                db=db,
                window_days=window_days,
                critical_days=critical_days,
                include_overdue=False,
            ),
            selected_tipo_proceso,
        )
        overdue_alerts = [
            item
            for item in self._filter_items_by_type(
                self.alerts_service.list_process_alert_items(
                    db=db,
                    window_days=window_days,
                    critical_days=critical_days,
                    include_overdue=True,
                ),
                selected_tipo_proceso,
            )
            if item.severity == "vencido"
        ]

        if include_overdue:
            display_alerts = (overdue_alerts + active_alerts)[:limit]
        else:
            display_alerts = active_alerts[:limit]

        type_index: dict[str, dict[str, int | str]] = defaultdict(
            lambda: {
                "tipo_proceso_codigo": "",
                "tipo_proceso_nombre": "",
                "total_processes": 0,
                "active_processes": 0,
                "closed_processes": 0,
                "total_alerts": 0,
                "critical_alerts": 0,
                "upcoming_alerts": 0,
                "overdue_alerts": 0,
            }
        )

        for process in processes:
            code = process.tipo_proceso.codigo
            bucket = type_index[code]
            bucket["tipo_proceso_codigo"] = code
            bucket["tipo_proceso_nombre"] = process.tipo_proceso.nombre
            bucket["total_processes"] += 1
            if self.alerts_service._is_closed_process(process):
                bucket["closed_processes"] += 1
            else:
                bucket["active_processes"] += 1

        for item in active_alerts:
            bucket = type_index[item.tipo_proceso_codigo]
            bucket["tipo_proceso_codigo"] = item.tipo_proceso_codigo
            bucket["tipo_proceso_nombre"] = item.tipo_proceso_nombre
            bucket["total_alerts"] += 1
            if item.severity in {"critico", "hoy"}:
                bucket["critical_alerts"] += 1
            elif item.severity == "proximo":
                bucket["upcoming_alerts"] += 1

        for item in overdue_alerts:
            bucket = type_index[item.tipo_proceso_codigo]
            bucket["tipo_proceso_codigo"] = item.tipo_proceso_codigo
            bucket["tipo_proceso_nombre"] = item.tipo_proceso_nombre
            bucket["total_alerts"] += 1
            bucket["overdue_alerts"] += 1

        type_summaries = [
            DashboardTypeSummary(**payload)
            for payload in sorted(
                type_index.values(),
                key=lambda payload: (
                    -int(payload["critical_alerts"]),
                    -int(payload["upcoming_alerts"]),
                    -int(payload["overdue_alerts"]),
                    -int(payload["total_processes"]),
                    str(payload["tipo_proceso_nombre"]),
                ),
            )
        ]

        alert_summary = self.alerts_service._build_summary(
            display_alerts if include_overdue else active_alerts
        )
        if not include_overdue:
            alert_summary.overdue = len(overdue_alerts)
            alert_summary.total = (
                alert_summary.due_today
                + alert_summary.critical
                + alert_summary.upcoming
                + alert_summary.overdue
            )

        overview = DashboardOverview(
            total_processes=len(processes),
            active_processes=len(active_processes),
            closed_processes=len(processes) - len(active_processes),
            process_types=len(type_summaries),
            entities_count=len({process.entidad_afectada_id for process in processes if process.entidad_afectada_id}),
            total_alerts=(
                len(active_alerts) + len(overdue_alerts)
                if not include_overdue
                else len(display_alerts)
            ),
            critical_alerts=sum(1 for item in active_alerts if item.severity in {"critico", "hoy"}),
            upcoming_alerts=sum(1 for item in active_alerts if item.severity == "proximo"),
            overdue_alerts=len(overdue_alerts),
        )

        return DashboardResponse(
            generated_at=datetime.now(),
            window_days=window_days,
            critical_days=critical_days,
            selected_tipo_proceso=selected_tipo_proceso,
            top_alerts_limit=limit,
            alert_summary=alert_summary,
            overview=overview,
            type_summaries=type_summaries,
            top_alerts=display_alerts,
        )

    @staticmethod
    def _normalize_tipo(tipo_proceso: str | None) -> str | None:
        if not tipo_proceso:
            return None
        normalized = tipo_proceso.strip().upper()
        return normalized or None

    @staticmethod
    def _filter_items_by_type(items, selected_tipo_proceso: str | None):
        if not selected_tipo_proceso:
            return items
        return [
            item
            for item in items
            if (item.tipo_proceso_codigo or "").strip().upper() == selected_tipo_proceso
        ]
