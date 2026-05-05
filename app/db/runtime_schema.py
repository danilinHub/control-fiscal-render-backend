from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def ensure_runtime_schema(engine: Engine) -> None:
    inspector = inspect(engine)
    with engine.begin() as connection:
        process_columns = {column["name"] for column in inspector.get_columns("procesos")}
        if "eliminado" not in process_columns:
            connection.execute(
                text(
                    "ALTER TABLE procesos "
                    "ADD COLUMN eliminado TINYINT(1) NOT NULL DEFAULT 0"
                )
            )
        if "eliminado_at" not in process_columns:
            connection.execute(
                text(
                    "ALTER TABLE procesos "
                    "ADD COLUMN eliminado_at DATETIME NULL"
                )
            )

        entity_columns = {column["name"] for column in inspector.get_columns("entidades_afectadas")}
        if "activa" not in entity_columns:
            connection.execute(
                text(
                    "ALTER TABLE entidades_afectadas "
                    "ADD COLUMN activa TINYINT(1) NOT NULL DEFAULT 1"
                )
            )
        if "eliminado_at" not in entity_columns:
            connection.execute(
                text(
                    "ALTER TABLE entidades_afectadas "
                    "ADD COLUMN eliminado_at DATETIME NULL"
                )
            )
        if "merged_into_id" not in entity_columns:
            connection.execute(
                text(
                    "ALTER TABLE entidades_afectadas "
                    "ADD COLUMN merged_into_id BIGINT NULL"
                )
            )

        user_columns = {column["name"] for column in inspector.get_columns("usuarios")}
        if "failed_login_attempts" not in user_columns:
            connection.execute(
                text(
                    "ALTER TABLE usuarios "
                    "ADD COLUMN failed_login_attempts INT NOT NULL DEFAULT 0"
                )
            )
        if "locked_until" not in user_columns:
            connection.execute(
                text(
                    "ALTER TABLE usuarios "
                    "ADD COLUMN locked_until DATETIME NULL"
                )
            )
        if "last_failed_login_at" not in user_columns:
            connection.execute(
                text(
                    "ALTER TABLE usuarios "
                    "ADD COLUMN last_failed_login_at DATETIME NULL"
                )
            )
        if "last_login_at" not in user_columns:
            connection.execute(
                text(
                    "ALTER TABLE usuarios "
                    "ADD COLUMN last_login_at DATETIME NULL"
                )
            )

        if not inspector.has_table("proceso_relaciones"):
            connection.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS proceso_relaciones ("
                    "id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,"
                    "proceso_id BIGINT NOT NULL,"
                    "proceso_relacionado_id BIGINT NOT NULL,"
                    "tipo_relacion VARCHAR(50) NOT NULL,"
                    "observaciones TEXT NULL,"
                    "usuario_id BIGINT NULL,"
                    "created_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP,"
                    "updated_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
                    "CONSTRAINT uq_proceso_relaciones_unica UNIQUE (proceso_id, proceso_relacionado_id, tipo_relacion),"
                    "INDEX ix_proceso_relaciones_proceso_id (proceso_id),"
                    "INDEX ix_proceso_relaciones_proceso_relacionado_id (proceso_relacionado_id),"
                    "INDEX ix_proceso_relaciones_tipo_relacion (tipo_relacion),"
                    "INDEX ix_proceso_relaciones_usuario_id (usuario_id),"
                    "CONSTRAINT fk_proceso_relaciones_proceso FOREIGN KEY (proceso_id) REFERENCES procesos (id),"
                    "CONSTRAINT fk_proceso_relaciones_relacionado FOREIGN KEY (proceso_relacionado_id) REFERENCES procesos (id),"
                    "CONSTRAINT fk_proceso_relaciones_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios (id)"
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
                )
            )
