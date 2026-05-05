from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import datetime, timedelta

from app.db.session import SessionLocal
from app.services.alerts.email_notifications import EmailNotificationsService


logger = logging.getLogger(__name__)


class EmailNotificationScheduler:
    def __init__(self) -> None:
        self.service = EmailNotificationsService()
        self._task: asyncio.Task[None] | None = None
        self._shutdown_event = asyncio.Event()

    async def start(self) -> None:
        if self._task is not None:
            return
        self._shutdown_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop(), name="email-notification-scheduler")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._shutdown_event.set()
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run_loop(self) -> None:
        while not self._shutdown_event.is_set():
            try:
                await asyncio.to_thread(self.run_once)
            except Exception:  # noqa: BLE001
                logger.exception("Fallo el ciclo automático de notificaciones por correo.")
            try:
                await asyncio.wait_for(self._shutdown_event.wait(), timeout=60)
            except TimeoutError:
                continue

    def run_once(self) -> None:
        db = SessionLocal()
        try:
            config = self.service.get_auto_send_configuration_model(db)
            if config is None or not bool(config.auto_envio_activo):
                return

            interval_minutes = max(1, int(config.auto_envio_intervalo_minutos or 15))
            reminder_days = max(1, int(config.auto_envio_dias_anticipacion or 3))
            now = datetime.now()
            if config.ultimo_auto_envio_at and now - config.ultimo_auto_envio_at < timedelta(
                minutes=interval_minutes
            ):
                return

            if not self.service._smtp_configured():  # noqa: SLF001
                self.service.mark_auto_send_run(
                    db,
                    ok=False,
                    message="SMTP no está configurado o habilitado para el autoenvío.",
                )
                return

            cycle_started_at = datetime.now()
            generated = self.service.prepare_notifications(
                db=db,
                window_days=reminder_days,
                critical_days=reminder_days,
                include_overdue=False,
                only_critical=False,
                limit_alerts=500,
                recipient_override=None,
            )
            sent = self.service.send_notifications(
                db=db,
                limit=500,
                dry_run=False,
                include_error=True,
                scheduled_after=cycle_started_at,
                actor_user_id=int(config.updated_by_user_id) if config.updated_by_user_id else None,
            )
            self.service.mark_auto_send_run(
                db,
                ok=True,
                message=(
                    f"Autoenvío ejecutado. Preparados: {generated.prepared + generated.updated}. "
                    f"Enviados: {sent.sent}. Errores: {sent.errors}."
                ),
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error en la ejecución automática de correos.")
            with suppress(Exception):
                self.service.mark_auto_send_run(db, ok=False, message=str(exc))
        finally:
            db.close()
