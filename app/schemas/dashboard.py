from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.alerts import ProcessAlertItem, ProcessAlertSummary


class DashboardOverview(BaseModel):
    total_processes: int = 0
    active_processes: int = 0
    closed_processes: int = 0
    process_types: int = 0
    entities_count: int = 0
    total_alerts: int = 0
    critical_alerts: int = 0
    upcoming_alerts: int = 0
    overdue_alerts: int = 0


class DashboardTypeSummary(BaseModel):
    tipo_proceso_codigo: str
    tipo_proceso_nombre: str
    total_processes: int = 0
    active_processes: int = 0
    closed_processes: int = 0
    total_alerts: int = 0
    critical_alerts: int = 0
    upcoming_alerts: int = 0
    overdue_alerts: int = 0


class DashboardResponse(BaseModel):
    generated_at: datetime
    window_days: int
    critical_days: int
    selected_tipo_proceso: str | None = None
    top_alerts_limit: int
    alert_summary: ProcessAlertSummary
    overview: DashboardOverview
    type_summaries: list[DashboardTypeSummary] = Field(default_factory=list)
    top_alerts: list[ProcessAlertItem] = Field(default_factory=list)
