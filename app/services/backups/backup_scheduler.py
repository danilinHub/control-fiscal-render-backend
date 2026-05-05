from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import datetime, timedelta

from app.db.session import SessionLocal
from app.services.backups.database_backup import DatabaseBackupService


logger = logging.getLogger(__name__)


class DatabaseBackupScheduler:
    def __init__(self) -> None:
        self.service = DatabaseBackupService()
        self._task: asyncio.Task[None] | None = None
        self._shutdown_event = asyncio.Event()

    async def start(self) -> None:
        if self._task is not None:
            return
        self._shutdown_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop(), name="database-backup-scheduler")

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
                logger.exception("Falló el ciclo automático de respaldos.")
            try:
                await asyncio.wait_for(self._shutdown_event.wait(), timeout=60)
            except TimeoutError:
                continue

    def run_once(self) -> None:
        db = SessionLocal()
        try:
            config = self.service.get_auto_backup_configuration_model(db)
            if config is None or not bool(config.auto_respaldo_activo):
                return

            interval_hours = max(1, int(config.intervalo_horas or 24))
            now = datetime.now()
            if config.ultimo_respaldo_at and now - config.ultimo_respaldo_at < timedelta(hours=interval_hours):
                return

            result = self.service.create_backup(
                db=db,
                actor_user_id=int(config.updated_by_user_id) if config.updated_by_user_id else None,
                triggered_by="automatico",
            )
            self.service.mark_auto_backup_run(
                db=db,
                ok=True,
                message=f"Auto-respaldo ejecutado: {result.file.filename}",
                filename=result.file.filename,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error en la ejecución automática del respaldo.")
            with suppress(Exception):
                self.service.mark_auto_backup_run(
                    db=db,
                    ok=False,
                    message=str(exc),
                    filename=None,
                )
        finally:
            db.close()
