from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class EmailNotificationSummary(BaseModel):
    total: int = 0
    pending: int = 0
    sent: int = 0
    error: int = 0
    canceled: int = 0


class EmailNotificationItem(BaseModel):
    id: int
    proceso_id: int
    etapa_proceso_id: int | None = None
    numero_expediente: str
    tipo_proceso_nombre: str
    entidad_afectada: str | None = None
    destinatario: str | None = None
    asunto: str | None = None
    estado: str | None = None
    fecha_programada: datetime | None = None
    fecha_envio: datetime | None = None
    fecha_referencia: date | None = None
    error_envio: str | None = None
    regla_evento: str | None = None
    regla_nombre_etapa: str | None = None


class EmailRecipientConfig(BaseModel):
    main_recipient: str | None = None
    additional_recipients: list[str] = Field(default_factory=list)
    effective_recipients: list[str] = Field(default_factory=list)
    auto_send_enabled: bool = False
    auto_send_reminder_days: int = 3
    auto_send_interval_minutes: int = 15
    last_auto_run_at: datetime | None = None
    last_auto_run_ok: bool | None = None
    last_auto_run_message: str | None = None
    updated_at: datetime | None = None
    updated_by_name: str | None = None


class EmailNotificationListResponse(BaseModel):
    smtp_enabled: bool = False
    smtp_configured: bool = False
    default_recipient: str | None = None
    recipient_config: EmailRecipientConfig | None = None
    summary: EmailNotificationSummary
    items: list[EmailNotificationItem] = Field(default_factory=list)


class EmailNotificationGenerateRequest(BaseModel):
    dias: int = Field(default=30, ge=1, le=365)
    critico_dias: int = Field(default=7, ge=0, le=90)
    incluir_vencidos: bool = False
    solo_criticas: bool = False
    limite_alertas: int = Field(default=200, ge=1, le=1000)
    destinatario_override: str | None = Field(default=None, max_length=255)


class EmailNotificationGenerateResponse(BaseModel):
    ok: bool = True
    message: str
    prepared: int = 0
    updated: int = 0
    skipped: int = 0
    pending_total: int = 0


class EmailRecipientConfigUpdateRequest(BaseModel):
    main_recipient: str | None = Field(default=None, max_length=255)
    additional_recipients: list[str] = Field(default_factory=list)
    auto_send_enabled: bool = False
    auto_send_reminder_days: int = Field(default=3, ge=1, le=90)
    auto_send_interval_minutes: int = Field(default=15, ge=1, le=1440)


class EmailRecipientConfigActionResponse(BaseModel):
    ok: bool = True
    message: str
    config: EmailRecipientConfig


class EmailNotificationSendRequest(BaseModel):
    limite: int = Field(default=25, ge=1, le=500)
    dry_run: bool = True
    incluir_error: bool = True


class EmailNotificationSendResponse(BaseModel):
    ok: bool = True
    message: str
    attempted: int = 0
    sent: int = 0
    simulated: int = 0
    errors: int = 0


class EmailNotificationActionResponse(BaseModel):
    ok: bool = True
    message: str
