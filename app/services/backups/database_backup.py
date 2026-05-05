from __future__ import annotations

import gzip
import threading
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import pymysql
from sqlalchemy import inspect, select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.db.session import SessionLocal, engine
from app.models import ConfiguracionRespaldoBD
from app.schemas.backups import (
    BackupConfigActionResponse,
    BackupConfigResponse,
    BackupFileItem,
    BackupListResponse,
    BackupRestoreResponse,
    BackupRunResponse,
)
from app.services.audit_log import AuditLogService


settings = get_settings()
BACKEND_ROOT = Path(__file__).resolve().parents[3]
BACKUP_LOCK = threading.Lock()
RESTORE_CONFIRMATION_TEXT = "RESTAURAR"
audit_log_service = AuditLogService()


class DatabaseBackupService:
    def __init__(self) -> None:
        self._config_table_checked = False

    def list_backups(self, db: Session) -> BackupListResponse:
        config = self.get_configuration(db)
        items = [self._to_backup_file_item(path) for path in self._list_backup_files()]
        return BackupListResponse(config=config, total=len(items), items=items)

    def get_configuration(self, db: Session) -> BackupConfigResponse:
        self._ensure_config_table(db)
        config = self._get_or_create_default_config(db)
        return BackupConfigResponse(
            auto_backup_enabled=bool(config.auto_respaldo_activo),
            interval_hours=max(1, int(config.intervalo_horas or settings.backup_default_interval_hours or 24)),
            retention_files=max(1, int(config.retencion_archivos or settings.backup_default_retention_files or 14)),
            storage_dir=str(self._storage_dir()),
            last_run_at=config.ultimo_respaldo_at,
            last_run_ok=config.ultimo_respaldo_ok,
            last_run_message=config.ultimo_respaldo_mensaje,
            last_backup_filename=config.ultimo_archivo_nombre,
            last_restore_at=config.ultimo_restore_at,
            last_restore_ok=config.ultimo_restore_ok,
            last_restore_message=config.ultimo_restore_mensaje,
            last_restore_filename=config.ultimo_restore_archivo_nombre,
            updated_at=config.updated_at,
            updated_by_name=config.updated_by.nombre if config.updated_by else None,
        )

    def update_configuration(
        self,
        db: Session,
        *,
        auto_backup_enabled: bool,
        interval_hours: int,
        retention_files: int,
        actor_user_id: int,
    ) -> BackupConfigActionResponse:
        self._ensure_config_table(db)
        config = self._get_config_model(db)
        if config is None:
            config = ConfiguracionRespaldoBD()
            db.add(config)
            db.flush()

        previous_snapshot = (
            f"auto={bool(config.auto_respaldo_activo)} | "
            f"intervalo_horas={int(config.intervalo_horas or settings.backup_default_interval_hours or 24)} | "
            f"retencion_archivos={int(config.retencion_archivos or settings.backup_default_retention_files or 14)}"
        )

        config.auto_respaldo_activo = bool(auto_backup_enabled)
        config.intervalo_horas = max(1, int(interval_hours or settings.backup_default_interval_hours or 24))
        config.retencion_archivos = max(1, int(retention_files or settings.backup_default_retention_files or 14))
        config.updated_by_user_id = actor_user_id
        config.updated_at = datetime.now()
        audit_log_service.log_event(
            db,
            table_name="configuracion_respaldos_bd",
            record_id=int(config.id),
            action="evento.configuracion_actualizada",
            summary=(
                f"Configuración de respaldos actualizada: auto={bool(config.auto_respaldo_activo)}, "
                f"intervalo_horas={int(config.intervalo_horas)}, retencion_archivos={int(config.retencion_archivos)}."
            ),
            actor_user_id=actor_user_id,
            previous_value=previous_snapshot,
        )
        db.commit()
        db.refresh(config)

        return BackupConfigActionResponse(
            message="Se actualizó la configuración automática de respaldos.",
            config=self.get_configuration(db),
        )

    def get_auto_backup_configuration_model(self, db: Session) -> ConfiguracionRespaldoBD | None:
        self._ensure_config_table(db)
        return self._get_or_create_default_config(db)

    def create_backup(
        self,
        db: Session,
        *,
        actor_user_id: int | None,
        triggered_by: str = "manual",
    ) -> BackupRunResponse:
        self._ensure_config_table(db)
        if not BACKUP_LOCK.acquire(blocking=False):
            raise ValueError("Ya hay un respaldo en ejecución. Espera un momento e intenta otra vez.")

        try:
            return self._create_backup_internal(
                db=db,
                actor_user_id=actor_user_id,
                triggered_by=triggered_by,
            )
        finally:
            BACKUP_LOCK.release()

    def restore_backup(
        self,
        db: Session,
        *,
        filename: str,
        confirmation_text: str,
        actor_user_id: int,
    ) -> BackupRestoreResponse:
        self._ensure_config_table(db)
        normalized_confirmation = (confirmation_text or "").strip().upper()
        if normalized_confirmation != RESTORE_CONFIRMATION_TEXT:
            raise ValueError(f'Para restaurar debes escribir "{RESTORE_CONFIRMATION_TEXT}" exactamente.')

        restore_file = self.resolve_backup_file(filename)
        if not BACKUP_LOCK.acquire(blocking=False):
            raise ValueError("Ya hay un respaldo o restauración en ejecución. Espera un momento e intenta otra vez.")

        safety_backup: BackupRunResponse | None = None
        try:
            safety_backup = self._create_backup_internal(
                db=db,
                actor_user_id=actor_user_id,
                triggered_by="pre_restore",
                protected_filenames={restore_file.name},
            )

            db.close()
            engine.dispose()

            executed_statements = self._restore_database(restore_file)
            engine.dispose()
            self._persist_restore_run(
                ok=True,
                message=(
                    f"Restauración completada con {executed_statements} sentencia(s). "
                    f"Se generó un respaldo de seguridad previo: {safety_backup.file.filename}."
                ),
                filename=restore_file.name,
                actor_user_id=actor_user_id,
            )
            return BackupRestoreResponse(
                message=(
                    f"Se restauró el respaldo {restore_file.name}. "
                    f"Antes de hacerlo se creó el respaldo de seguridad {safety_backup.file.filename}."
                ),
                restored_file=self._to_backup_file_item(restore_file),
                safety_backup_file=safety_backup.file,
                removed_files=safety_backup.removed_files,
            )
        except Exception as exc:  # noqa: BLE001
            engine.dispose()
            self._persist_restore_run(
                ok=False,
                message=str(exc),
                filename=restore_file.name,
                actor_user_id=actor_user_id,
            )
            raise ValueError(f"No fue posible restaurar el respaldo: {exc}") from exc
        finally:
            BACKUP_LOCK.release()

    def resolve_backup_file(self, filename: str) -> Path:
        safe_name = Path(filename or "").name
        if not safe_name or safe_name != filename:
            raise ValueError("El nombre del respaldo no es válido.")

        backup_path = self._storage_dir() / safe_name
        if not backup_path.exists() or not backup_path.is_file():
            raise ValueError("El respaldo solicitado no existe.")
        return backup_path

    def mark_auto_backup_run(
        self,
        db: Session,
        *,
        ok: bool,
        message: str,
        filename: str | None = None,
    ) -> None:
        self._mark_backup_run(
            db=db,
            ok=ok,
            message=message,
            filename=filename,
            actor_user_id=None,
        )

    def _create_backup_internal(
        self,
        *,
        db: Session,
        actor_user_id: int | None,
        triggered_by: str,
        protected_filenames: set[str] | None = None,
    ) -> BackupRunResponse:
        backup_path: Path | None = None
        try:
            backup_dir = self._storage_dir()
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = backup_dir / self._build_backup_filename(triggered_by)
            tables_count = self._export_database(backup_path)
            removed_files = self._enforce_retention(
                db,
                protected_filenames=(protected_filenames or set()) | {backup_path.name},
            )
            self._mark_backup_run(
                db=db,
                ok=True,
                message=f"Respaldo completado con {tables_count} tabla(s).",
                filename=backup_path.name,
                actor_user_id=actor_user_id,
            )
            return BackupRunResponse(
                message=f"Respaldo creado correctamente: {backup_path.name}",
                file=self._to_backup_file_item(backup_path),
                removed_files=removed_files,
            )
        except Exception as exc:  # noqa: BLE001
            if backup_path and backup_path.exists():
                backup_path.unlink(missing_ok=True)
            self._mark_backup_run(
                db=db,
                ok=False,
                message=str(exc),
                filename=backup_path.name if backup_path else None,
                actor_user_id=actor_user_id,
            )
            raise ValueError(f"No fue posible crear el respaldo: {exc}") from exc

    def _mark_backup_run(
        self,
        *,
        db: Session,
        ok: bool,
        message: str,
        filename: str | None,
        actor_user_id: int | None,
    ) -> None:
        self._ensure_config_table(db)
        config = self._get_config_model(db)
        if config is None:
            config = ConfiguracionRespaldoBD(
                auto_respaldo_activo=True,
                intervalo_horas=max(1, int(settings.backup_default_interval_hours or 24)),
                retencion_archivos=max(1, int(settings.backup_default_retention_files or 14)),
            )
            db.add(config)
            db.flush()
        config.ultimo_respaldo_at = datetime.now()
        config.ultimo_respaldo_ok = bool(ok)
        config.ultimo_respaldo_mensaje = (message or "").strip()[:2000] or None
        config.ultimo_archivo_nombre = filename
        if actor_user_id:
            config.updated_by_user_id = actor_user_id
        config.updated_at = datetime.now()
        action = "evento.respaldo_creado" if ok else "evento.respaldo_error"
        actor_label = "manual" if actor_user_id else "automatico"
        audit_log_service.log_event(
            db,
            table_name="respaldos",
            record_id=int(config.id) if config.id is not None else None,
            action=action,
            summary=(
                f"Respaldo {actor_label} {'completado' if ok else 'fallido'}"
                f"{f' ({filename})' if filename else ''}: {(message or '').strip()[:500]}"
            ),
            actor_user_id=actor_user_id,
            previous_value=filename,
        )
        db.commit()

    def _persist_restore_run(
        self,
        *,
        ok: bool,
        message: str,
        filename: str | None,
        actor_user_id: int | None,
    ) -> None:
        self._config_table_checked = False
        try:
            with SessionLocal() as restore_db:
                self._mark_restore_run(
                    db=restore_db,
                    ok=ok,
                    message=message,
                    filename=filename,
                    actor_user_id=actor_user_id,
                )
        except Exception:
            # Si la base quedó en un estado donde aún no se puede registrar el resultado,
            # preferimos no ocultar el resultado principal de la restauración.
            pass

    def _mark_restore_run(
        self,
        *,
        db: Session,
        ok: bool,
        message: str,
        filename: str | None,
        actor_user_id: int | None,
    ) -> None:
        self._ensure_config_table(db)
        config = self._get_config_model(db)
        if config is None:
            config = ConfiguracionRespaldoBD(
                auto_respaldo_activo=True,
                intervalo_horas=max(1, int(settings.backup_default_interval_hours or 24)),
                retencion_archivos=max(1, int(settings.backup_default_retention_files or 14)),
            )
            db.add(config)
            db.flush()
        config.ultimo_restore_at = datetime.now()
        config.ultimo_restore_ok = bool(ok)
        config.ultimo_restore_mensaje = (message or "").strip()[:2000] or None
        config.ultimo_restore_archivo_nombre = filename
        if actor_user_id:
            config.updated_by_user_id = actor_user_id
        config.updated_at = datetime.now()
        audit_log_service.log_event(
            db,
            table_name="respaldos",
            record_id=int(config.id) if config.id is not None else None,
            action="evento.restauracion_exitosa" if ok else "evento.restauracion_fallida",
            summary=(
                f"Restauración {'completada' if ok else 'fallida'}"
                f"{f' ({filename})' if filename else ''}: {(message or '').strip()[:500]}"
            ),
            actor_user_id=actor_user_id,
            previous_value=filename,
        )
        db.commit()

    def _ensure_config_table(self, db: Session) -> None:
        if self._config_table_checked:
            return
        bind = db.get_bind()
        ConfiguracionRespaldoBD.__table__.create(bind=bind, checkfirst=True)
        inspector = inspect(bind)
        columns = {
            column["name"]
            for column in inspector.get_columns(ConfiguracionRespaldoBD.__tablename__)
        }
        alter_statements: list[str] = []
        if "ultimo_restore_at" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_respaldos_bd "
                "ADD COLUMN ultimo_restore_at DATETIME NULL"
            )
        if "ultimo_restore_ok" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_respaldos_bd "
                "ADD COLUMN ultimo_restore_ok TINYINT(1) NULL"
            )
        if "ultimo_restore_mensaje" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_respaldos_bd "
                "ADD COLUMN ultimo_restore_mensaje TEXT NULL"
            )
        if "ultimo_restore_archivo_nombre" not in columns:
            alter_statements.append(
                "ALTER TABLE configuracion_respaldos_bd "
                "ADD COLUMN ultimo_restore_archivo_nombre TEXT NULL"
            )
        if alter_statements:
            with bind.begin() as connection:
                for statement in alter_statements:
                    connection.execute(text(statement))
        self._config_table_checked = True

    def _get_config_model(self, db: Session) -> ConfiguracionRespaldoBD | None:
        return db.scalar(
            select(ConfiguracionRespaldoBD)
            .options(selectinload(ConfiguracionRespaldoBD.updated_by))
            .order_by(ConfiguracionRespaldoBD.id.asc())
            .limit(1)
        )

    def _get_or_create_default_config(self, db: Session) -> ConfiguracionRespaldoBD:
        config = self._get_config_model(db)
        if config is not None:
            return config

        config = ConfiguracionRespaldoBD(
            auto_respaldo_activo=True,
            intervalo_horas=max(1, int(settings.backup_default_interval_hours or 24)),
            retencion_archivos=max(1, int(settings.backup_default_retention_files or 14)),
        )
        db.add(config)
        db.commit()
        db.refresh(config)
        return config

    def _storage_dir(self) -> Path:
        configured = Path(settings.backup_storage_dir)
        return configured if configured.is_absolute() else (BACKEND_ROOT / configured).resolve()

    def _list_backup_files(self) -> list[Path]:
        backup_dir = self._storage_dir()
        if not backup_dir.exists():
            return []
        return sorted(
            backup_dir.glob("*.sql.gz"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )

    def _to_backup_file_item(self, path: Path) -> BackupFileItem:
        stat = path.stat()
        modified_at = datetime.fromtimestamp(stat.st_mtime)
        return BackupFileItem(
            filename=path.name,
            size_bytes=stat.st_size,
            size_label=self._format_size(stat.st_size),
            modified_at=modified_at,
            download_url=f"/api/v1/respaldos/archivo/{quote(path.name)}",
        )

    def _enforce_retention(
        self,
        db: Session,
        protected_filenames: set[str] | None = None,
    ) -> list[str]:
        config = self._get_config_model(db)
        retention = (
            max(1, int(config.retencion_archivos or settings.backup_default_retention_files or 14))
            if config
            else max(1, int(settings.backup_default_retention_files or 14))
        )
        protected = {name for name in (protected_filenames or set()) if name}
        removed: list[str] = []
        removable_files = [path for path in self._list_backup_files() if path.name not in protected]
        overflow_count = max(0, len(self._list_backup_files()) - retention)
        for old_path in removable_files[-overflow_count:]:
            removed.append(old_path.name)
            old_path.unlink(missing_ok=True)
        return removed

    def _build_backup_filename(self, triggered_by: str) -> str:
        database_name = make_url(settings.database_url).database or "control_fiscal"
        safe_db_name = "".join(
            character if character.isalnum() or character in {"_", "-"} else "_"
            for character in database_name
        )
        lowered = (triggered_by or "").strip().lower()
        if lowered.startswith("auto"):
            suffix = "auto"
        elif lowered.startswith("pre_restore"):
            suffix = "pre_restore"
        else:
            suffix = "manual"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return f"{safe_db_name}_{timestamp}_{suffix}.sql.gz"

    def _export_database(self, output_path: Path) -> int:
        connection = self._database_connection(include_database=True)
        url = make_url(settings.database_url)
        tables_count = 0
        try:
            with gzip.open(output_path, "wt", encoding="utf-8") as stream:
                stream.write("-- Control Fiscal Backup\n")
                stream.write(f"-- Generated at {datetime.now().isoformat()}\n")
                stream.write(f"-- Database: {url.database}\n\n")
                stream.write("SET NAMES utf8mb4;\n")
                stream.write("SET FOREIGN_KEY_CHECKS=0;\n\n")

                with connection.cursor() as cursor:
                    cursor.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    cursor.execute("START TRANSACTION")
                    cursor.execute("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")
                    tables = [row[0] for row in cursor.fetchall()]
                    tables_count = len(tables)

                    for table_name in tables:
                        escaped_table = self._escape_identifier(table_name)
                        cursor.execute(f"SHOW CREATE TABLE `{escaped_table}`")
                        create_row = cursor.fetchone()
                        if not create_row:
                            continue
                        create_statement = create_row[1]
                        stream.write(f"--\n-- Estructura de tabla `{table_name}`\n--\n")
                        stream.write(f"DROP TABLE IF EXISTS `{escaped_table}`;\n")
                        stream.write(f"{create_statement};\n\n")

                    batch_size = max(50, int(settings.backup_fetch_batch_size or 300))
                    for table_name in tables:
                        escaped_table = self._escape_identifier(table_name)
                        cursor.execute(f"SELECT * FROM `{escaped_table}`")
                        columns = [description[0] for description in cursor.description or []]
                        if not columns:
                            continue
                        column_list = ", ".join(f"`{self._escape_identifier(column)}`" for column in columns)
                        while True:
                            rows = cursor.fetchmany(batch_size)
                            if not rows:
                                break
                            values_sql = ",\n".join(
                                "(" + ", ".join(self._sql_literal(value) for value in row) + ")"
                                for row in rows
                            )
                            stream.write(
                                f"INSERT INTO `{escaped_table}` ({column_list}) VALUES\n{values_sql};\n\n"
                            )
                    connection.rollback()

                stream.write("SET FOREIGN_KEY_CHECKS=1;\n")
        finally:
            connection.close()
        return tables_count

    def _restore_database(self, backup_path: Path) -> int:
        connection = self._database_connection(include_database=True)
        statements_executed = 0
        try:
            with gzip.open(backup_path, "rt", encoding="utf-8") as stream:
                sql_text = stream.read()

            statements = self._split_sql_statements(sql_text)
            with connection.cursor() as cursor:
                for statement in statements:
                    normalized = statement.strip()
                    if not normalized:
                        continue
                    cursor.execute(normalized)
                    statements_executed += 1
            connection.commit()
        except Exception:
            try:
                connection.rollback()
            except Exception:
                pass
            raise
        finally:
            connection.close()
        return statements_executed

    def _database_connection(self, *, include_database: bool) -> pymysql.connections.Connection:
        url = make_url(settings.database_url)
        if not url.drivername.startswith("mysql"):
            raise ValueError("El módulo de respaldos solo está soportado para MySQL.")
        if include_database and not url.database:
            raise ValueError("No se encontró el nombre de la base de datos en DATABASE_URL.")

        return pymysql.connect(
            host=url.host or "127.0.0.1",
            port=int(url.port or 3306),
            user=url.username or "",
            password=url.password or "",
            database=url.database if include_database else None,
            charset="utf8mb4",
            autocommit=False,
            cursorclass=pymysql.cursors.Cursor,
        )

    @staticmethod
    def _split_sql_statements(sql_text: str) -> list[str]:
        statements: list[str] = []
        buffer: list[str] = []
        in_single = False
        in_double = False
        in_backtick = False
        in_line_comment = False
        in_block_comment = False
        index = 0
        length = len(sql_text)

        while index < length:
            char = sql_text[index]
            next_char = sql_text[index + 1] if index + 1 < length else ""
            prev_char = sql_text[index - 1] if index > 0 else "\n"

            if in_line_comment:
                if char == "\n":
                    in_line_comment = False
                index += 1
                continue

            if in_block_comment:
                if char == "*" and next_char == "/":
                    in_block_comment = False
                    index += 2
                    continue
                index += 1
                continue

            if not in_single and not in_double and not in_backtick:
                if char == "-" and next_char == "-" and prev_char in {"\n", "\r", "\t", " "}:
                    in_line_comment = True
                    index += 2
                    continue
                if char == "/" and next_char == "*":
                    in_block_comment = True
                    index += 2
                    continue
                if char == "'":
                    in_single = True
                    buffer.append(char)
                    index += 1
                    continue
                if char == '"':
                    in_double = True
                    buffer.append(char)
                    index += 1
                    continue
                if char == "`":
                    in_backtick = True
                    buffer.append(char)
                    index += 1
                    continue
                if char == ";":
                    statement = "".join(buffer).strip()
                    if statement:
                        statements.append(statement)
                    buffer = []
                    index += 1
                    continue
                buffer.append(char)
                index += 1
                continue

            buffer.append(char)

            if in_single:
                if char == "\\" and index + 1 < length:
                    buffer.append(sql_text[index + 1])
                    index += 2
                    continue
                if char == "'":
                    if next_char == "'":
                        buffer.append(next_char)
                        index += 2
                        continue
                    in_single = False
                index += 1
                continue

            if in_double:
                if char == "\\" and index + 1 < length:
                    buffer.append(sql_text[index + 1])
                    index += 2
                    continue
                if char == '"':
                    if next_char == '"':
                        buffer.append(next_char)
                        index += 2
                        continue
                    in_double = False
                index += 1
                continue

            if in_backtick:
                if char == "`":
                    if next_char == "`":
                        buffer.append(next_char)
                        index += 2
                        continue
                    in_backtick = False
                index += 1

        statement = "".join(buffer).strip()
        if statement:
            statements.append(statement)
        return statements

    @staticmethod
    def _escape_identifier(value: str) -> str:
        return str(value).replace("`", "``")

    @staticmethod
    def _sql_literal(value: object) -> str:
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, Decimal):
            return format(value, "f")
        if isinstance(value, float):
            return repr(value)
        if isinstance(value, datetime):
            return f"'{value.strftime('%Y-%m-%d %H:%M:%S')}'"
        if isinstance(value, date):
            return f"'{value.strftime('%Y-%m-%d')}'"
        if isinstance(value, bytes):
            return f"X'{value.hex()}'"

        text_value = str(value)
        text_value = text_value.replace("\\", "\\\\")
        text_value = text_value.replace("'", "''")
        text_value = text_value.replace("\0", "\\0")
        text_value = text_value.replace("\n", "\\n")
        text_value = text_value.replace("\r", "\\r")
        text_value = text_value.replace("\t", "\\t")
        return f"'{text_value}'"

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        value = float(size_bytes)
        units = ["B", "KB", "MB", "GB", "TB"]
        for unit in units:
            if value < 1024 or unit == units[-1]:
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{size_bytes} B"
