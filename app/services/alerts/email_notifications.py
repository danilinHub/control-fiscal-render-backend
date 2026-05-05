from __future__ import annotations

import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from html import escape
from pathlib import Path

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.security import is_admin_role
from app.models import (
    ConfiguracionNotificacionEmail,
    HistorialCambio,
    NotificacionEmail,
    Proceso,
    ReglaNotificacion,
    Usuario,
)
from app.schemas.email_notifications import (
    EmailNotificationActionResponse,
    EmailRecipientConfig,
    EmailRecipientConfigActionResponse,
    EmailNotificationGenerateResponse,
    EmailNotificationItem,
    EmailNotificationListResponse,
    EmailNotificationSendResponse,
    EmailNotificationSummary,
)
from app.services.alerts.process_alerts import AlertCandidate, ProcessAlertsService
from app.services.audit_log import AuditLogService


settings = get_settings()
audit_log_service = AuditLogService()

PENDING_STATE = "PENDIENTE"
SENT_STATE = "ENVIADO"
ERROR_STATE = "ERROR"
CANCELED_STATE = "CANCELADA"
SENDABLE_STATES = {PENDING_STATE, ERROR_STATE}
CRITICAL_SEVERITIES = {"critico", "hoy", "vencido"}


class EmailNotificationsService:
    def __init__(self, alerts_service: ProcessAlertsService | None = None) -> None:
        self.alerts_service = alerts_service or ProcessAlertsService()
        self._config_table_checked = False

    def list_notifications(
        self,
        db: Session,
        *,
        estado: str | None = None,
        limite: int = 25,
    ) -> EmailNotificationListResponse:
        filters = []
        if estado:
            filters.append(NotificacionEmail.estado == estado.strip().upper())

        notifications = db.scalars(
            select(NotificacionEmail)
            .where(*filters)
            .options(
                selectinload(NotificacionEmail.proceso).selectinload(Proceso.tipo_proceso),
                selectinload(NotificacionEmail.proceso).selectinload(Proceso.entidad_afectada),
            )
            .order_by(NotificacionEmail.created_at.desc(), NotificacionEmail.id.desc())
            .limit(limite)
        ).all()

        summary_rows = db.execute(
            select(NotificacionEmail.estado, func.count())
            .where(*filters)
            .group_by(NotificacionEmail.estado)
        ).all()
        summary = EmailNotificationSummary(
            total=sum(int(row[1]) for row in summary_rows),
            pending=sum(int(row[1]) for row in summary_rows if (row[0] or "").upper() == PENDING_STATE),
            sent=sum(int(row[1]) for row in summary_rows if (row[0] or "").upper() == SENT_STATE),
            error=sum(int(row[1]) for row in summary_rows if (row[0] or "").upper() == ERROR_STATE),
            canceled=sum(int(row[1]) for row in summary_rows if (row[0] or "").upper() == CANCELED_STATE),
        )
        recipient_config = self.get_recipient_configuration(db)

        rules_map = self._load_rules_map(
            db,
            [
                int(notification.regla_notificacion_id)
                for notification in notifications
                if notification.regla_notificacion_id is not None
            ],
        )
        items = [
            self._to_schema_item(notification, rules_map.get(int(notification.regla_notificacion_id or 0)))
            for notification in notifications
        ]
        return EmailNotificationListResponse(
            smtp_enabled=bool(settings.smtp_enabled),
            smtp_configured=self._smtp_configured(),
            default_recipient=recipient_config.main_recipient
            or (recipient_config.effective_recipients[0] if recipient_config.effective_recipients else None),
            recipient_config=recipient_config,
            summary=summary,
            items=items,
        )

    def get_recipient_configuration(self, db: Session) -> EmailRecipientConfig:
        self._ensure_config_table(db)
        config = self._get_recipient_configuration_model(db)
        configured_recipients = self._configured_recipients_from_model(config)
        effective_recipients = configured_recipients or self._fallback_recipients(db)
        return EmailRecipientConfig(
            main_recipient=config.correo_principal if config else None,
            additional_recipients=self._additional_recipients_from_model(config),
            effective_recipients=effective_recipients,
            auto_send_enabled=bool(config.auto_envio_activo) if config else False,
            auto_send_reminder_days=max(1, int(config.auto_envio_dias_anticipacion or 3))
            if config
            else 3,
            auto_send_interval_minutes=max(1, int(config.auto_envio_intervalo_minutos or 15))
            if config
            else 15,
            last_auto_run_at=config.ultimo_auto_envio_at if config else None,
            last_auto_run_ok=config.ultimo_auto_envio_ok if config else None,
            last_auto_run_message=config.ultimo_auto_envio_mensaje if config else None,
            updated_at=config.updated_at if config else None,
            updated_by_name=config.updated_by.nombre if config and config.updated_by else None,
        )

    def update_recipient_configuration(
        self,
        db: Session,
        *,
        main_recipient: str | None,
        additional_recipients: list[str],
        auto_send_enabled: bool,
        auto_send_reminder_days: int,
        auto_send_interval_minutes: int,
        actor_user_id: int,
    ) -> EmailRecipientConfigActionResponse:
        self._ensure_config_table(db)
        normalized_main = self._normalize_email_address(main_recipient, strict=True) if main_recipient else None
        normalized_additional = self._normalize_email_list(additional_recipients, strict=True)
        if normalized_main:
            normalized_additional = [
                email for email in normalized_additional if email != normalized_main
            ]

        config = self._get_recipient_configuration_model(db)
        if config is None:
            config = ConfiguracionNotificacionEmail()
            db.add(config)
            db.flush()

        previous_snapshot = (
            f"principal={config.correo_principal or 'sin_correo'} | "
            f"adicionales={config.correos_adicionales or 'sin_correos'} | "
            f"auto={bool(config.auto_envio_activo)} | "
            f"dias={int(config.auto_envio_dias_anticipacion or 3)} | "
            f"intervalo={int(config.auto_envio_intervalo_minutos or 15)}"
        )

        config.correo_principal = normalized_main
        config.correos_adicionales = "\n".join(normalized_additional) if normalized_additional else None
        config.auto_envio_activo = bool(auto_send_enabled)
        config.auto_envio_dias_anticipacion = max(1, int(auto_send_reminder_days or 3))
        config.auto_envio_intervalo_minutos = max(1, int(auto_send_interval_minutes or 15))
        config.updated_by_user_id = actor_user_id
        config.updated_at = datetime.now()
        audit_log_service.log_event(
            db,
            table_name="configuracion_notificaciones_email",
            record_id=int(config.id),
            action="evento.configuracion_actualizada",
            summary=(
                f"Configuración de correos actualizada: principal={config.correo_principal or 'sin_correo'}, "
                f"adicionales={len(normalized_additional)}, auto={bool(config.auto_envio_activo)}, "
                f"dias={int(config.auto_envio_dias_anticipacion)}, "
                f"intervalo_minutos={int(config.auto_envio_intervalo_minutos)}."
            ),
            actor_user_id=actor_user_id,
            previous_value=previous_snapshot,
        )
        db.commit()
        db.refresh(config)

        return EmailRecipientConfigActionResponse(
            message="Se actualizó la configuración automática de correos y autoenvío.",
            config=self.get_recipient_configuration(db),
        )

    def get_auto_send_configuration_model(
        self,
        db: Session,
    ) -> ConfiguracionNotificacionEmail | None:
        self._ensure_config_table(db)
        return self._get_recipient_configuration_model(db)

    def mark_auto_send_run(
        self,
        db: Session,
        *,
        ok: bool,
        message: str,
    ) -> None:
        self._ensure_config_table(db)
        config = self._get_recipient_configuration_model(db)
        if config is None:
            config = ConfiguracionNotificacionEmail()
            db.add(config)
            db.flush()
        config.ultimo_auto_envio_at = datetime.now()
        config.ultimo_auto_envio_ok = bool(ok)
        config.ultimo_auto_envio_mensaje = (message or "").strip()[:2000] or None
        db.commit()

    def prepare_notifications(
        self,
        db: Session,
        *,
        window_days: int,
        critical_days: int,
        include_overdue: bool,
        only_critical: bool,
        limit_alerts: int,
        recipient_override: str | None,
        actor_user_id: int | None = None,
    ) -> EmailNotificationGenerateResponse:
        override = (
            self._normalize_email_address(recipient_override, strict=True)
            if recipient_override
            else None
        )
        candidates = self.alerts_service.list_process_alert_candidates(
            db=db,
            window_days=window_days,
            critical_days=critical_days,
            include_overdue=include_overdue,
        )
        if only_critical:
            candidates = [candidate for candidate in candidates if candidate.severity in CRITICAL_SEVERITIES]
        candidates = candidates[:limit_alerts]
        grouped_candidates = self._group_candidates_by_process(candidates)

        process_map = self._load_process_map(db, list(grouped_candidates))
        configured_recipients = self._configured_recipients(db)
        admin_emails = self._list_admin_emails(db)
        now = datetime.now()
        prepared = 0
        updated = 0
        skipped = 0

        for process_id, process_candidates in grouped_candidates.items():
            process = process_map.get(process_id)
            if process is None:
                skipped += 1
                continue

            rule = self._get_or_create_rule(
                db,
                process=process,
                window_days=window_days,
                include_overdue=include_overdue,
            )
            if rule is None:
                skipped += 1
                continue

            recipient = self._resolve_recipient(
                process=process,
                override_recipient=override,
                configured_recipients=configured_recipients,
                admin_emails=admin_emails,
            )
            if recipient is None:
                skipped += 1
                continue

            primary_candidate = self._pick_primary_candidate(process_candidates)
            wants_three_day_reminder = self._should_schedule_three_day_reminder(primary_candidate)
            notification = self._find_process_notification(
                db,
                process_id=process.id,
                rule_id=int(rule.id),
            )
            self._delete_unsent_process_duplicates(
                db,
                process_id=process.id,
                rule_id=int(rule.id),
                keep_id=int(notification.id) if notification else None,
            )

            reminder_already_sent = False
            if notification is not None and notification.fecha_referencia is not None:
                reminder_already_sent = self._was_three_day_reminder_sent(
                    db,
                    process_id=process.id,
                    reference_date=notification.fecha_referencia,
                )

            should_requeue_reminder = (
                notification is not None
                and (notification.estado or "").upper() == SENT_STATE
                and wants_three_day_reminder
                and not reminder_already_sent
                and notification.fecha_referencia == primary_candidate.due_date
            )

            should_start_new_cycle = (
                notification is not None
                and (notification.estado or "").upper() == SENT_STATE
                and notification.fecha_referencia != primary_candidate.due_date
            )

            if (
                notification is not None
                and (notification.estado or "").upper() == SENT_STATE
                and not should_requeue_reminder
                and not should_start_new_cycle
            ):
                skipped += 1
                continue

            subject = self._build_subject(primary_candidate, is_reminder=should_requeue_reminder)
            body = self._build_body(
                process=process,
                candidates=process_candidates,
                primary_candidate=primary_candidate,
                is_reminder=should_requeue_reminder,
            )

            if notification is None:
                notification = NotificacionEmail(
                    proceso_id=process.id,
                    etapa_proceso_id=None,
                    destinatario=recipient,
                    asunto=subject,
                    cuerpo=body,
                    estado=PENDING_STATE,
                    fecha_programada=now,
                    regla_notificacion_id=int(rule.id),
                    fecha_referencia=primary_candidate.due_date,
                )
                db.add(notification)
                prepared += 1
                continue

            notification.etapa_proceso_id = None
            notification.destinatario = recipient
            notification.asunto = subject
            notification.cuerpo = body
            notification.estado = PENDING_STATE
            notification.fecha_programada = now
            notification.fecha_referencia = primary_candidate.due_date
            notification.fecha_envio = None
            notification.error_envio = None
            updated += 1

        audit_log_service.log_event(
            db,
            table_name="notificaciones_email",
            record_id=None,
            action="evento.generacion_cola",
            summary=(
                f"Cola de correos generada: preparados={prepared}, actualizados={updated}, "
                f"omitidos={skipped}, solo_criticas={bool(only_critical)}, "
                f"destinatario_override={override or 'sin_override'}."
            ),
            actor_user_id=actor_user_id,
            previous_value=f"window_days={window_days}|critical_days={critical_days}|include_overdue={include_overdue}",
        )
        db.commit()
        pending_total = int(
            db.scalar(
                select(func.count()).select_from(NotificacionEmail).where(
                    NotificacionEmail.estado == PENDING_STATE
                )
            )
            or 0
        )

        return EmailNotificationGenerateResponse(
            message=(
                f"Se prepararon {prepared} correo(s), se actualizaron {updated} y se omitieron {skipped}."
            ),
            prepared=prepared,
            updated=updated,
            skipped=skipped,
            pending_total=pending_total,
        )

    def send_notifications(
        self,
        db: Session,
        *,
        limit: int,
        dry_run: bool,
        include_error: bool,
        scheduled_after: datetime | None = None,
        actor_user_id: int | None = None,
    ) -> EmailNotificationSendResponse:
        states = [PENDING_STATE]
        if include_error:
            states.append(ERROR_STATE)

        query = (
            select(NotificacionEmail)
            .where(NotificacionEmail.estado.in_(states))
            .options(
                selectinload(NotificacionEmail.proceso).selectinload(Proceso.tipo_proceso),
                selectinload(NotificacionEmail.proceso).selectinload(Proceso.entidad_afectada),
                selectinload(NotificacionEmail.proceso).selectinload(Proceso.estado_proceso),
                selectinload(NotificacionEmail.proceso).selectinload(Proceso.responsable),
            )
            .order_by(
                NotificacionEmail.fecha_programada.asc(),
                NotificacionEmail.created_at.asc(),
                NotificacionEmail.id.asc(),
            )
        )
        if scheduled_after is not None:
            query = query.where(NotificacionEmail.fecha_programada >= scheduled_after)

        notifications = db.scalars(query.limit(limit)).all()

        if not notifications:
            return EmailNotificationSendResponse(
                message="No hay correos pendientes para enviar.",
                attempted=0,
                sent=0,
                simulated=0,
                errors=0,
            )

        if not dry_run and not self._smtp_configured():
            raise ValueError(
                "Debes configurar SMTP_HOST, SMTP_FROM_EMAIL y habilitar SMTP_ENABLED para enviar correos."
            )

        process_ids = [int(notification.proceso_id) for notification in notifications]
        process_map = self._load_process_map(db, process_ids)
        current_candidates = self._load_current_candidates_map(db, process_ids)
        configured_recipients = self._configured_recipients(db)
        admin_emails = self._list_admin_emails(db)

        attempted = 0
        sent = 0
        simulated = 0
        errors = 0

        for notification in notifications:
            attempted += 1
            self._refresh_notification_content(
                notification=notification,
                process=process_map.get(int(notification.proceso_id)),
                process_candidates=current_candidates.get(int(notification.proceso_id), []),
                configured_recipients=configured_recipients,
                admin_emails=admin_emails,
            )
            if dry_run:
                simulated += 1
                continue

            try:
                process = process_map.get(int(notification.proceso_id))
                process_candidates = current_candidates.get(int(notification.proceso_id), [])
                reference_candidate = (
                    self._pick_candidate_for_notification(
                        process_candidates,
                        reference_date=notification.fecha_referencia,
                    )
                    if process_candidates
                    else None
                )
                html_body = self._build_html_body(
                    process=process,
                    candidates=process_candidates,
                    primary_candidate=reference_candidate,
                    is_reminder=self._is_three_day_reminder(notification),
                )
                self._send_notification_email(notification, html_body=html_body)
                notification.estado = SENT_STATE
                notification.fecha_envio = datetime.now()
                notification.error_envio = None
                sent += 1
                is_three_day = self._is_three_day_reminder(notification)
                audit_log_service.log_event(
                    db,
                    table_name="notificaciones_email",
                    record_id=int(notification.id),
                    action=(
                        "evento.correo_recordatorio_3_dias"
                        if is_three_day
                        else "evento.correo_enviado"
                    ),
                    summary=(
                        f"Correo enviado a {notification.destinatario or 'sin destinatario'} "
                        f"para el proceso {notification.proceso_id}."
                    ),
                    actor_user_id=actor_user_id,
                    previous_value=(
                        notification.fecha_referencia.isoformat()
                        if is_three_day and notification.fecha_referencia
                        else notification.destinatario
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                notification.estado = ERROR_STATE
                notification.error_envio = str(exc)
                errors += 1
                audit_log_service.log_event(
                    db,
                    table_name="notificaciones_email",
                    record_id=int(notification.id),
                    action="evento.correo_error",
                    summary=f"Error al enviar correo del proceso {notification.proceso_id}: {str(exc)[:500]}",
                    actor_user_id=actor_user_id,
                    previous_value=notification.destinatario,
                )

        if not dry_run:
            db.commit()

        message = (
            f"Simulación completada sobre {attempted} correo(s)."
            if dry_run
            else f"Se enviaron {sent} correo(s) y {errors} quedaron con error."
        )
        return EmailNotificationSendResponse(
            message=message,
            attempted=attempted,
            sent=sent,
            simulated=simulated,
            errors=errors,
        )

    def restore_notification(
        self,
        db: Session,
        *,
        notification_id: int,
        actor_user_id: int | None,
    ) -> EmailNotificationActionResponse | None:
        notification = db.get(NotificacionEmail, notification_id)
        if notification is None:
            return None

        if (notification.estado or "").upper() not in {CANCELED_STATE, ERROR_STATE}:
            return EmailNotificationActionResponse(
                message="La notificación ya está activa o ya fue enviada."
            )

        notification.estado = PENDING_STATE
        notification.error_envio = None
        if notification.fecha_programada is None:
            notification.fecha_programada = datetime.now()
        audit_log_service.log_event(
            db,
            table_name="notificaciones_email",
            record_id=int(notification.id),
            action="evento.restauracion",
            summary=f"Notificación {notification.id} reactivada para el proceso {notification.proceso_id}.",
            actor_user_id=actor_user_id,
            previous_value=notification.estado,
        )
        db.commit()
        return EmailNotificationActionResponse(
            message=f"La notificación {notification.id} volvió a pendiente."
        )

    def _load_current_candidates_map(
        self,
        db: Session,
        process_ids: list[int],
    ) -> dict[int, list[AlertCandidate]]:
        if not process_ids:
            return {}
        candidates = self.alerts_service.list_process_alert_candidates(
            db=db,
            window_days=3650,
            critical_days=settings.alert_critical_days,
            include_overdue=True,
        )
        filtered = [candidate for candidate in candidates if candidate.proceso_id in process_ids]
        return self._group_candidates_by_process(filtered)

    def _refresh_notification_content(
        self,
        *,
        notification: NotificacionEmail,
        process: Proceso | None,
        process_candidates: list[AlertCandidate],
        configured_recipients: list[str],
        admin_emails: list[str],
    ) -> None:
        if process is None:
            return

        recipient = self._resolve_recipient(
            process=process,
            override_recipient=None,
            configured_recipients=configured_recipients,
            admin_emails=admin_emails,
        )
        if recipient:
            notification.destinatario = recipient

        if not process_candidates:
            return

        reference_candidate = self._pick_candidate_for_notification(
            process_candidates,
            reference_date=notification.fecha_referencia,
        )
        is_reminder = self._is_three_day_reminder(notification)
        notification.asunto = self._build_subject(reference_candidate, is_reminder=is_reminder)
        notification.cuerpo = self._build_body(
            process=process,
            candidates=process_candidates,
            primary_candidate=reference_candidate,
            is_reminder=is_reminder,
        )
        notification.fecha_referencia = reference_candidate.due_date

    def _load_process_map(self, db: Session, process_ids: list[int]) -> dict[int, Proceso]:
        if not process_ids:
            return {}
        processes = db.scalars(
            select(Proceso)
            .where(Proceso.id.in_(process_ids))
            .options(
                selectinload(Proceso.tipo_proceso),
                selectinload(Proceso.estado_proceso),
                selectinload(Proceso.entidad_afectada),
                selectinload(Proceso.responsable),
            )
        ).all()
        return {int(process.id): process for process in processes}

    def _ensure_config_table(self, db: Session) -> None:
        if self._config_table_checked:
            return
        bind = db.get_bind()
        ConfiguracionNotificacionEmail.__table__.create(bind=bind, checkfirst=True)
        inspector = inspect(bind)
        columns = {
            column["name"]
            for column in inspector.get_columns(ConfiguracionNotificacionEmail.__tablename__)
        }
        alter_statements: list[str] = []
        if "auto_envio_activo" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_notificaciones_email "
                "ADD COLUMN auto_envio_activo TINYINT(1) NOT NULL DEFAULT 0"
            )
        if "auto_envio_dias_anticipacion" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_notificaciones_email "
                "ADD COLUMN auto_envio_dias_anticipacion INT NOT NULL DEFAULT 3"
            )
        if "auto_envio_intervalo_minutos" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_notificaciones_email "
                "ADD COLUMN auto_envio_intervalo_minutos INT NOT NULL DEFAULT 15"
            )
        if "ultimo_auto_envio_at" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_notificaciones_email "
                "ADD COLUMN ultimo_auto_envio_at DATETIME NULL"
            )
        if "ultimo_auto_envio_ok" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_notificaciones_email "
                "ADD COLUMN ultimo_auto_envio_ok TINYINT(1) NULL"
            )
        if "ultimo_auto_envio_mensaje" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_notificaciones_email "
                "ADD COLUMN ultimo_auto_envio_mensaje TEXT NULL"
            )
        if alter_statements:
            with bind.begin() as connection:
                for statement in alter_statements:
                    connection.execute(text(statement))
        self._config_table_checked = True

    def _get_recipient_configuration_model(
        self,
        db: Session,
    ) -> ConfiguracionNotificacionEmail | None:
        return db.scalar(
            select(ConfiguracionNotificacionEmail)
            .options(selectinload(ConfiguracionNotificacionEmail.updated_by))
            .order_by(ConfiguracionNotificacionEmail.id.asc())
            .limit(1)
        )

    def _configured_recipients(self, db: Session) -> list[str]:
        self._ensure_config_table(db)
        config = self._get_recipient_configuration_model(db)
        return self._configured_recipients_from_model(config)

    def _configured_recipients_from_model(
        self,
        config: ConfiguracionNotificacionEmail | None,
    ) -> list[str]:
        recipients: list[str] = []
        if config and config.correo_principal:
            main_recipient = self._normalize_email_address(config.correo_principal)
            if main_recipient:
                recipients.append(main_recipient)
        for email in self._additional_recipients_from_model(config):
            if email not in recipients:
                recipients.append(email)
        return recipients

    def _additional_recipients_from_model(
        self,
        config: ConfiguracionNotificacionEmail | None,
    ) -> list[str]:
        if config is None:
            return []
        return self._normalize_email_list(config.correos_adicionales)

    def _fallback_recipients(self, db: Session) -> list[str]:
        default_recipient = self._normalize_email_address(settings.notifications_default_recipient)
        if default_recipient:
            return [default_recipient]
        admin_emails = self._list_admin_emails(db)
        return admin_emails[:1]

    def _list_admin_emails(self, db: Session) -> list[str]:
        users = db.scalars(
            select(Usuario).where(Usuario.activo.is_(True)).order_by(Usuario.nombre.asc())
        ).all()
        emails: list[str] = []
        for user in users:
            if not is_admin_role(user.rol):
                continue
            normalized = self._normalize_email_address(user.email)
            if normalized and normalized not in emails:
                emails.append(normalized)
        return emails

    def _resolve_recipient(
        self,
        *,
        process: Proceso,
        override_recipient: str | None,
        configured_recipients: list[str],
        admin_emails: list[str],
    ) -> str | None:
        if override_recipient:
            return override_recipient

        if configured_recipients:
            return ", ".join(configured_recipients)

        if process.responsable and process.responsable.activo:
            recipient = self._normalize_email_address(process.responsable.email)
            if recipient:
                return recipient

        default_recipient = self._normalize_email_address(settings.notifications_default_recipient)
        if default_recipient:
            return default_recipient

        return admin_emails[0] if admin_emails else None

    def _get_or_create_rule(
        self,
        db: Session,
        *,
        process: Proceso,
        window_days: int,
        include_overdue: bool,
    ) -> ReglaNotificacion | None:
        query = select(ReglaNotificacion).where(
            ReglaNotificacion.tipo_proceso_id == process.tipo_proceso_id,
            ReglaNotificacion.evento == "CORREO_PROCESO_RESUMEN",
            ReglaNotificacion.nombre_etapa.is_(None),
        )

        rule = db.scalar(query.limit(1))
        if rule is not None:
            return rule if rule.activa else None

        rule = ReglaNotificacion(
            tipo_proceso_id=process.tipo_proceso_id,
            nombre_etapa=None,
            dias_antes=window_days,
            dias_despues=window_days if include_overdue else 0,
            evento="CORREO_PROCESO_RESUMEN",
            activa=True,
        )
        db.add(rule)
        db.flush()
        return rule

    def _load_rules_map(self, db: Session, rule_ids: list[int]) -> dict[int, ReglaNotificacion]:
        if not rule_ids:
            return {}
        rules = db.scalars(select(ReglaNotificacion).where(ReglaNotificacion.id.in_(rule_ids))).all()
        return {int(rule.id): rule for rule in rules}

    @staticmethod
    def _group_candidates_by_process(
        candidates: list[AlertCandidate],
    ) -> dict[int, list[AlertCandidate]]:
        grouped: dict[int, list[AlertCandidate]] = {}
        for candidate in candidates:
            grouped.setdefault(candidate.proceso_id, []).append(candidate)
        return grouped

    @staticmethod
    def _pick_primary_candidate(candidates: list[AlertCandidate]) -> AlertCandidate:
        ordered = sorted(
            candidates,
            key=lambda item: (
                item.days_remaining,
                item.due_date,
                item.source_label,
            ),
        )
        return ordered[0]

    def _pick_candidate_for_notification(
        self,
        candidates: list[AlertCandidate],
        *,
        reference_date,
    ) -> AlertCandidate:
        if reference_date is not None:
            for candidate in candidates:
                if candidate.due_date == reference_date:
                    return candidate
        return self._pick_primary_candidate(candidates)

    @staticmethod
    def _should_schedule_three_day_reminder(candidate: AlertCandidate) -> bool:
        return candidate.days_remaining <= 3

    def _find_process_notification(
        self,
        db: Session,
        *,
        process_id: int,
        rule_id: int,
    ) -> NotificacionEmail | None:
        return db.scalar(
            select(NotificacionEmail)
            .where(
                NotificacionEmail.proceso_id == process_id,
            )
            .order_by(NotificacionEmail.id.desc())
            .limit(1)
        )

    def _delete_unsent_process_duplicates(
        self,
        db: Session,
        *,
        process_id: int,
        rule_id: int,
        keep_id: int | None,
    ) -> None:
        duplicates = db.scalars(
            select(NotificacionEmail).where(
                NotificacionEmail.proceso_id == process_id,
                NotificacionEmail.estado.in_([PENDING_STATE, ERROR_STATE]),
            )
        ).all()
        for duplicate in duplicates:
            if keep_id is not None and int(duplicate.id) == keep_id:
                continue
            db.delete(duplicate)

    def _was_three_day_reminder_sent(
        self,
        db: Session,
        *,
        process_id: int,
        reference_date,
    ) -> bool:
        if reference_date is None:
            return False
        value = reference_date.isoformat()
        existing = db.scalar(
            select(HistorialCambio.id).where(
                HistorialCambio.tabla_afectada == "notificaciones_email",
                HistorialCambio.campo == "evento.correo_recordatorio_3_dias",
                HistorialCambio.valor_anterior == value,
                HistorialCambio.valor_nuevo.like(f"%proceso {process_id}%"),
            )
        )
        return existing is not None

    def _to_schema_item(
        self,
        notification: NotificacionEmail,
        rule: ReglaNotificacion | None,
    ) -> EmailNotificationItem:
        process = notification.proceso
        return EmailNotificationItem(
            id=int(notification.id),
            proceso_id=int(notification.proceso_id),
            etapa_proceso_id=int(notification.etapa_proceso_id) if notification.etapa_proceso_id else None,
            numero_expediente=process.numero_expediente if process else f"Proceso {notification.proceso_id}",
            tipo_proceso_nombre=process.tipo_proceso.nombre if process and process.tipo_proceso else "Proceso",
            entidad_afectada=process.entidad_afectada.nombre
            if process and process.entidad_afectada
            else None,
            destinatario=notification.destinatario,
            asunto=notification.asunto,
            estado=notification.estado,
            fecha_programada=notification.fecha_programada,
            fecha_envio=notification.fecha_envio,
            fecha_referencia=notification.fecha_referencia,
            error_envio=notification.error_envio,
            regla_evento=rule.evento if rule else None,
            regla_nombre_etapa=rule.nombre_etapa if rule else None,
        )

    def _build_subject(self, candidate: AlertCandidate, *, is_reminder: bool) -> str:
        if is_reminder:
            return (
                f"[Control Fiscal] Recordatorio 3 días · "
                f"{candidate.tipo_proceso_nombre} · {candidate.numero_expediente}"
            )
        severity_label = {
            "vencido": "Vencido",
            "hoy": "Vence hoy",
            "critico": "Crítico",
            "proximo": "Próximo a vencer",
        }.get(candidate.severity, "Alerta")
        return (
            f"Control Fiscal {severity_label} · "
            f"{candidate.tipo_proceso_nombre} · {candidate.numero_expediente}"
        )

    def _build_body(
        self,
        *,
        process: Proceso,
        candidates: list[AlertCandidate],
        primary_candidate: AlertCandidate,
        is_reminder: bool,
    ) -> str:
        base_url = settings.app_public_base_url.rstrip("/")
        responsable = process.responsable.nombre if process.responsable else "Sin responsable asignado"
        estado = process.estado_proceso.nombre if process.estado_proceso else "Sin estado"
        entidad = process.entidad_afectada.nombre if process.entidad_afectada else "Sin entidad registrada"
        relative = self._relative_days_label(primary_candidate.days_remaining)
        details = []
        for candidate in sorted(candidates, key=lambda item: (item.days_remaining, item.due_date, item.source_label))[:5]:
            details.append(
                f"- {candidate.source_label}: {candidate.due_date.isoformat()} ({self._relative_days_label(candidate.days_remaining)})"
            )
        details_block = "\n".join(details)
        intro = (
            "Este es el recordatorio único de 3 días antes del vencimiento."
            if is_reminder
            else "El sistema de Control Fiscal detectó una alerta que requiere seguimiento."
        )
        return (
            "Hola,\n\n"
            f"{intro}\n\n"
            "INFORMACIÓN PRINCIPAL\n"
            f"PROCESO: {primary_candidate.numero_expediente}\n"
            f"Tipo: {primary_candidate.tipo_proceso_nombre}\n"
            f"Entidad afectada: {entidad}\n"
            f"Estado actual: {estado}\n"
            f"Responsable: {responsable}\n\n"
            "ALERTA IMPORTANTE\n"
            f"ALERTA: {primary_candidate.source_label}\n"
            f"Fecha: {primary_candidate.due_date.isoformat()}\n"
            f"SITUACIÓN: {relative}\n\n"
            "RESUMEN DE ALERTAS\n"
            f"{details_block}\n\n"
            "VER DETALLE EN LA APLICACIÓN:\n"
            f"{base_url}/procesos\n\n"
            "Este correo fue generado automáticamente por la\n"
            "Contraloría Municipal de Popayán."
        )

    def _build_html_body(
        self,
        *,
        process: Proceso | None,
        candidates: list[AlertCandidate],
        primary_candidate: AlertCandidate | None,
        is_reminder: bool,
    ) -> str | None:
        if process is None or primary_candidate is None:
            return None

        base_url = settings.app_public_base_url.rstrip("/")
        responsible = process.responsable.nombre if process.responsable else "Sin responsable asignado"
        state = process.estado_proceso.nombre if process.estado_proceso else "Sin estado"
        entity = process.entidad_afectada.nombre if process.entidad_afectada else "Sin entidad registrada"
        relative = self._relative_days_label(primary_candidate.days_remaining)
        details = sorted(candidates, key=lambda item: (item.days_remaining, item.due_date, item.source_label))[:5]
        details_html = "".join(
            (
                "<li style=\"margin:0 0 8px 0;color:#23416f;font-size:15px;line-height:1.55;\">"
                f"<strong>{escape(candidate.source_label)}</strong>: "
                f"{escape(candidate.due_date.isoformat())} "
                f"({escape(self._relative_days_label(candidate.days_remaining))})"
                "</li>"
            )
            for candidate in details
        )
        intro = (
            "Este es el recordatorio único de 3 días antes del vencimiento."
            if is_reminder
            else "El sistema de Control Fiscal detectó una alerta que requiere seguimiento."
        )
        process_title = escape(primary_candidate.numero_expediente)
        process_type = escape(primary_candidate.tipo_proceso_nombre)
        entity_name = escape(entity)
        state_name = escape(state)
        responsible_name = escape(responsible)
        alert_name = escape(primary_candidate.source_label)
        due_date = escape(primary_candidate.due_date.isoformat())
        relative_label = escape(relative)
        app_url = escape(f"{base_url}/procesos")
        logo_block = ""
        if self._logo_asset() is not None:
            logo_block = (
                "<div style=\"text-align:center;margin:0 0 18px 0;\">"
                "<img src=\"cid:logo-contraloria-popayan\" "
                "alt=\"Contraloría Municipal de Popayán\" "
                "style=\"width:110px;max-width:110px;height:auto;display:inline-block;\" />"
                "</div>"
            )

        return (
            "<!DOCTYPE html>"
            "<html lang=\"es\">"
            "<body style=\"margin:0;padding:24px;background:#eaf5ff;font-family:Arial,'Segoe UI',sans-serif;color:#183153;\">"
            "<div style=\"max-width:720px;margin:0 auto;background:#ffffff;border:1px solid #dce9fb;"
            "border-radius:26px;padding:26px 30px 28px 30px;box-shadow:0 10px 28px rgba(15,63,150,0.08);\">"
            f"{logo_block}"
            "<p style=\"margin:0 0 14px 0;font-size:17px;line-height:1.6;color:#27466f;\">Hola,</p>"
            f"<p style=\"margin:0 0 22px 0;font-size:17px;line-height:1.7;color:#49698f;\">{escape(intro)}</p>"
            "<div style=\"background:#edf7ff;border:1px solid #d8eafb;border-radius:22px;padding:22px 18px 18px 18px;margin:0 0 18px 0;\">"
            "<div style=\"font-size:20px;font-weight:800;letter-spacing:0.01em;color:#1f4aa3;margin:0 0 14px 0;\">INFORMACIÓN PRINCIPAL</div>"
            "<table role=\"presentation\" style=\"width:100%;border-collapse:collapse;\">"
            "<tr><td style=\"padding:0 0 10px 0;font-size:16px;color:#36527c;\"><strong style=\"color:#1f4aa3;\">PROCESO:</strong> "
            f"{process_title}</td></tr>"
            "<tr><td style=\"padding:0 0 10px 0;font-size:16px;color:#36527c;\"><strong style=\"color:#1f4aa3;\">Tipo:</strong> "
            f"{process_type}</td></tr>"
            "<tr><td style=\"padding:0 0 10px 0;font-size:16px;color:#36527c;\"><strong style=\"color:#1f4aa3;\">Entidad afectada:</strong> "
            f"{entity_name}</td></tr>"
            "<tr><td style=\"padding:0 0 10px 0;font-size:16px;color:#36527c;\"><strong style=\"color:#1f4aa3;\">Estado actual:</strong> "
            f"{state_name}</td></tr>"
            "<tr><td style=\"padding:0;font-size:16px;color:#36527c;\"><strong style=\"color:#1f4aa3;\">Responsable:</strong> "
            f"{responsible_name}</td></tr>"
            "</table>"
            "</div>"
            "<div style=\"background:#fff4f3;border:1px solid #ffdede;border-radius:22px;padding:22px 18px 18px 18px;margin:0 0 18px 0;\">"
            "<div style=\"font-size:20px;font-weight:800;letter-spacing:0.01em;color:#c2412d;margin:0 0 14px 0;\">ALERTA IMPORTANTE</div>"
            "<table role=\"presentation\" style=\"width:100%;border-collapse:collapse;\">"
            "<tr><td style=\"padding:0 0 10px 0;font-size:16px;color:#8d3426;\"><strong>ALERTA:</strong> "
            f"{alert_name}</td></tr>"
            "<tr><td style=\"padding:0 0 10px 0;font-size:16px;color:#8d3426;\"><strong>Fecha:</strong> "
            f"{due_date}</td></tr>"
            "<tr><td style=\"padding:0;font-size:16px;color:#8d3426;\"><strong>SITUACIÓN:</strong> "
            f"{relative_label}</td></tr>"
            "</table>"
            "</div>"
            "<div style=\"background:#f5f9ff;border:1px solid #dfebfb;border-radius:22px;padding:22px 18px 18px 18px;margin:0 0 20px 0;\">"
            "<div style=\"font-size:20px;font-weight:800;letter-spacing:0.01em;color:#1f4aa3;margin:0 0 14px 0;\">RESUMEN DE ALERTAS</div>"
            f"<ul style=\"margin:0;padding-left:20px;\">{details_html}</ul>"
            "</div>"
            "<div style=\"text-align:center;margin:0 0 18px 0;\">"
            f"<a href=\"{app_url}\" style=\"display:inline-block;background:#2d57d8;color:#ffffff;text-decoration:none;"
            "font-weight:800;font-size:16px;padding:15px 28px;border-radius:14px;min-width:220px;text-align:center;"
            "box-shadow:0 8px 20px rgba(45,87,216,0.22);\">VER DETALLE EN LA APLICACIÓN</a>"
            "</div>"
            "<div style=\"padding-top:6px;font-size:14px;line-height:1.65;color:#5a7096;\">"
            "Este correo fue generado automáticamente por la Contraloría Municipal de Popayán."
            "</div>"
            "</div>"
            "</body>"
            "</html>"
        )

    @staticmethod
    def _relative_days_label(days_remaining: int) -> str:
        if days_remaining < 0:
            days = abs(days_remaining)
            return f"Venció hace {days} día{'s' if days != 1 else ''}."
        if days_remaining == 0:
            return "Vence hoy."
        if days_remaining == 1:
            return "Vence mañana."
        return f"Faltan {days_remaining} días."

    @staticmethod
    def _is_three_day_reminder(notification: NotificacionEmail) -> bool:
        return "Recordatorio 3 días" in (notification.asunto or "")

    def _send_notification_email(self, notification: NotificacionEmail, *, html_body: str | None = None) -> None:
        if not settings.smtp_enabled:
            raise ValueError("SMTP está deshabilitado en la configuración.")
        if not notification.destinatario:
            raise ValueError("La notificación no tiene destinatario definido.")
        recipients = self._normalize_email_list(notification.destinatario, strict=True)
        if not recipients:
            raise ValueError("La notificación no tiene correos válidos para el envío.")

        message = EmailMessage()
        message["Subject"] = notification.asunto or "Alerta de Control Fiscal"
        message["From"] = self._smtp_from_header()
        message["To"] = ", ".join(recipients)
        message.set_content(notification.cuerpo or "Sin contenido.")
        if html_body:
            message.add_alternative(html_body, subtype="html")
            logo_asset = self._logo_asset()
            if logo_asset is not None:
                logo_bytes, logo_subtype = logo_asset
                html_part = message.get_payload()[-1]
                html_part.add_related(
                    logo_bytes,
                    maintype="image",
                    subtype=logo_subtype,
                    cid="<logo-contraloria-popayan>",
                    disposition="inline",
                    filename=f"logo-contraloria-popayan.{logo_subtype}",
                )

        if settings.smtp_use_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            )
        else:
            client = smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            )

        with client:
            if not settings.smtp_use_ssl and settings.smtp_use_tls:
                client.starttls()
            if settings.smtp_username:
                client.login(settings.smtp_username, settings.smtp_password or "")
            client.send_message(message, to_addrs=recipients)

    def _smtp_configured(self) -> bool:
        from_email = self._smtp_from_email()
        return bool(settings.smtp_enabled and settings.smtp_host and from_email)

    def _smtp_from_email(self) -> str | None:
        return self._normalize_email_address(settings.smtp_from_email) or self._normalize_email_address(
            settings.smtp_username
        )

    def _smtp_from_header(self) -> str:
        from_email = self._smtp_from_email()
        if not from_email:
            raise ValueError("No hay correo remitente configurado para SMTP.")
        return formataddr((settings.smtp_from_name, from_email))

    @staticmethod
    def _logo_asset() -> tuple[bytes, str] | None:
        logo_path = Path(__file__).resolve().parents[2] / "web" / "static" / "marca-contraloria-popayan.png"
        if not logo_path.exists():
            return None
        return logo_path.read_bytes(), "png"

    @staticmethod
    def _normalize_email_address(value: str | None, *, strict: bool = False) -> str | None:
        if not value:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        _, parsed = parseaddr(normalized)
        parsed = parsed.strip().lower()
        if "@" not in parsed or "." not in parsed.split("@")[-1]:
            if strict:
                raise ValueError(f"Correo inválido: {value}")
            return None
        return parsed

    def _normalize_email_list(
        self,
        values: str | list[str] | None,
        *,
        strict: bool = False,
    ) -> list[str]:
        if values is None:
            return []
        if isinstance(values, str):
            raw_values = re.split(r"[,\n;]+", values)
        else:
            raw_values = values

        normalized: list[str] = []
        for value in raw_values:
            email = self._normalize_email_address(value, strict=strict)
            if email and email not in normalized:
                normalized.append(email)
        return normalized
