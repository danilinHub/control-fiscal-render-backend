from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps.auth import get_current_user, require_permission
from app.core.security import has_permission
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.schemas.alerts import NotificationBellItem, NotificationBellResponse, ProcessAlertsResponse
from app.schemas.email_notifications import (
    EmailNotificationActionResponse,
    EmailRecipientConfig,
    EmailRecipientConfigActionResponse,
    EmailRecipientConfigUpdateRequest,
    EmailNotificationGenerateRequest,
    EmailNotificationGenerateResponse,
    EmailNotificationListResponse,
    EmailNotificationSendRequest,
    EmailNotificationSendResponse,
)
from app.services.alerts.email_notifications import EmailNotificationsService
from app.services.alerts.process_alerts import ProcessAlertsService


router = APIRouter(prefix="/alertas", tags=["alertas"])
service = ProcessAlertsService()
email_service = EmailNotificationsService()


@router.get("/procesos", response_model=ProcessAlertsResponse)
def list_process_alerts(
    dias: int = Query(default=30, ge=1, le=365),
    critico_dias: int = Query(default=7, ge=0, le=90),
    limite: int = Query(default=100, ge=1, le=500),
    incluir_vencidos: bool = Query(default=False),
    _: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
    ) -> ProcessAlertsResponse:
    return service.build_process_alerts(
        db=db,
        window_days=dias,
        critical_days=critico_dias,
        limit=limite,
        include_overdue=incluir_vencidos,
    )


@router.get("/campana", response_model=NotificationBellResponse)
def get_notification_bell(
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationBellResponse:
    process_alerts = service.build_process_alerts(
        db=db,
        window_days=30,
        critical_days=7,
        limit=5,
        include_overdue=True,
    )
    email_summary = None
    if has_permission(current_user.rol_codigo, "alerts.email.manage"):
        email_summary = email_service.list_notifications(db=db, estado=None, limite=5).summary

    items = [
        NotificationBellItem(
            alert_key=item.alert_key,
            proceso_id=item.proceso_id,
            numero_expediente=item.numero_expediente,
            tipo_proceso_nombre=item.tipo_proceso_nombre,
            source_label=item.source_label,
            due_date=item.due_date,
            days_remaining=item.days_remaining,
            severity=item.severity,
            detail_url=f"/procesos?proceso={item.proceso_id}",
        )
        for item in process_alerts.items[:5]
    ]

    process_total = int(process_alerts.summary.total or 0)
    pending_email = int(email_summary.pending if email_summary else 0)
    error_email = int(email_summary.error if email_summary else 0)
    canceled_email = int(email_summary.canceled if email_summary else 0)
    sent_email = int(email_summary.sent if email_summary else 0)

    return NotificationBellResponse(
        generated_at=process_alerts.generated_at,
        total_badge=process_total + pending_email + error_email,
        process_alert_total=process_total,
        critical_alerts=int(process_alerts.summary.critical or 0),
        due_today_alerts=int(process_alerts.summary.due_today or 0),
        overdue_alerts=int(process_alerts.summary.overdue or 0),
        upcoming_alerts=int(process_alerts.summary.upcoming or 0),
        pending_email_notifications=pending_email,
        error_email_notifications=error_email,
        canceled_email_notifications=canceled_email,
        sent_email_notifications=sent_email,
        items=items,
    )


@router.get("/notificaciones-email", response_model=EmailNotificationListResponse)
def list_email_notifications(
    estado: str | None = Query(default=None),
    limite: int = Query(default=25, ge=1, le=200),
    _: AuthUserResponse = Depends(require_permission("alerts.email.manage")),
    db: Session = Depends(get_db),
) -> EmailNotificationListResponse:
    return email_service.list_notifications(db=db, estado=estado, limite=limite)


@router.get("/notificaciones-email/configuracion", response_model=EmailRecipientConfig)
def get_email_notification_config(
    _: AuthUserResponse = Depends(require_permission("alerts.email.manage")),
    db: Session = Depends(get_db),
) -> EmailRecipientConfig:
    return email_service.get_recipient_configuration(db=db)


@router.put("/notificaciones-email/configuracion", response_model=EmailRecipientConfigActionResponse)
def update_email_notification_config(
    payload: EmailRecipientConfigUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("alerts.email.manage")),
    db: Session = Depends(get_db),
) -> EmailRecipientConfigActionResponse:
    try:
        return email_service.update_recipient_configuration(
            db=db,
            main_recipient=payload.main_recipient,
            additional_recipients=payload.additional_recipients,
            auto_send_enabled=payload.auto_send_enabled,
            auto_send_reminder_days=payload.auto_send_reminder_days,
            auto_send_interval_minutes=payload.auto_send_interval_minutes,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/notificaciones-email/generar", response_model=EmailNotificationGenerateResponse)
def generate_email_notifications(
    payload: EmailNotificationGenerateRequest,
    current_user: AuthUserResponse = Depends(require_permission("alerts.email.manage")),
    db: Session = Depends(get_db),
) -> EmailNotificationGenerateResponse:
    try:
        return email_service.prepare_notifications(
            db=db,
            window_days=payload.dias,
            critical_days=payload.critico_dias,
            include_overdue=payload.incluir_vencidos,
            only_critical=payload.solo_criticas,
            limit_alerts=payload.limite_alertas,
            recipient_override=payload.destinatario_override,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/notificaciones-email/enviar", response_model=EmailNotificationSendResponse)
def send_email_notifications(
    payload: EmailNotificationSendRequest,
    current_user: AuthUserResponse = Depends(require_permission("alerts.email.manage")),
    db: Session = Depends(get_db),
) -> EmailNotificationSendResponse:
    try:
        return email_service.send_notifications(
            db=db,
            limit=payload.limite,
            dry_run=payload.dry_run,
            include_error=payload.incluir_error,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/notificaciones-email/{notification_id}/restaurar", response_model=EmailNotificationActionResponse)
def restore_email_notification(
    notification_id: int,
    current_user: AuthUserResponse = Depends(require_permission("alerts.email.manage")),
    db: Session = Depends(get_db),
) -> EmailNotificationActionResponse:
    result = email_service.restore_notification(
        db=db,
        notification_id=notification_id,
        actor_user_id=current_user.id,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Notificación no encontrada.")
    return result
