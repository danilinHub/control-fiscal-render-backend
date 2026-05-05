from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class ProcessAlertItem(BaseModel):
    alert_key: str
    proceso_id: int
    etapa_proceso_id: int | None = None
    numero_expediente: str
    tipo_proceso_codigo: str
    tipo_proceso_nombre: str
    estado_proceso_codigo: str | None = None
    estado_proceso_nombre: str | None = None
    entidad_afectada: str | None = None
    responsable_id: int | None = None
    source: str
    source_label: str
    stage_name: str | None = None
    due_date: date
    days_remaining: int
    severity: str


class ProcessAlertSummary(BaseModel):
    total: int = 0
    overdue: int = 0
    due_today: int = 0
    critical: int = 0
    upcoming: int = 0


class ProcessAlertsResponse(BaseModel):
    generated_at: datetime
    window_days: int
    critical_days: int
    include_overdue: bool = True
    summary: ProcessAlertSummary
    items: list[ProcessAlertItem] = Field(default_factory=list)


class NotificationBellItem(BaseModel):
    alert_key: str
    proceso_id: int
    numero_expediente: str
    tipo_proceso_nombre: str
    source_label: str
    due_date: date
    days_remaining: int
    severity: str
    detail_url: str


class NotificationBellResponse(BaseModel):
    generated_at: datetime
    total_badge: int = 0
    process_alert_total: int = 0
    critical_alerts: int = 0
    due_today_alerts: int = 0
    overdue_alerts: int = 0
    upcoming_alerts: int = 0
    pending_email_notifications: int = 0
    error_email_notifications: int = 0
    canceled_email_notifications: int = 0
    sent_email_notifications: int = 0
    items: list[NotificationBellItem] = Field(default_factory=list)
