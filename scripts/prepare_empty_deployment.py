from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import func, inspect, select, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.db.session import SessionLocal, engine
from app.models import (
    ConfiguracionNotificacionEmail,
    ConfiguracionRespaldoBD,
    EntidadAfectada,
    EtapaProceso,
    HistorialCambio,
    NotificacionEmail,
    Observacion,
    Pasf,
    Proceso,
    ProcesoRelacion,
    ReglaNotificacion,
    Usuario,
)
from app.models.cobro_coactivo import CobroCoactivo
from app.models.hallazgo import Hallazgo
from app.models.indagacion_preliminar import IndagacionPreliminar
from app.models.prf_ordinario import PrfOrdinario
from app.models.prf_verbal import PrfVerbal


DELETE_ORDER: list[tuple[str, object]] = [
    ("observaciones", Observacion),
    ("notificaciones_email", NotificacionEmail),
    ("etapas_proceso", EtapaProceso),
    ("proceso_relaciones", ProcesoRelacion),
    ("hallazgos", Hallazgo),
    ("indagaciones_preliminares", IndagacionPreliminar),
    ("prf_ordinarios", PrfOrdinario),
    ("prf_verbales", PrfVerbal),
    ("cobros_coactivos", CobroCoactivo),
    ("pasf", Pasf),
    ("historial_cambios", HistorialCambio),
    ("reglas_notificacion", ReglaNotificacion),
    ("procesos", Proceso),
    ("configuracion_notificaciones_email", ConfiguracionNotificacionEmail),
    ("configuracion_respaldos_bd", ConfiguracionRespaldoBD),
    ("entidades_afectadas", EntidadAfectada),
]


def count_rows(db, model: object) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


def build_summary(db) -> list[tuple[str, int]]:
    inspector = inspect(engine)
    rows: list[tuple[str, int]] = []
    for table_name, model in DELETE_ORDER:
        if inspector.has_table(table_name):
            rows.append((table_name, count_rows(db, model)))
    rows.append(("usuarios", count_rows(db, Usuario)))
    return rows


def purge_backup_files() -> int:
    settings = get_settings()
    backup_dir = Path(settings.backup_storage_dir)
    if not backup_dir.is_absolute():
        backup_dir = ROOT / backup_dir
    if not backup_dir.exists():
        return 0

    removed = 0
    for path in backup_dir.iterdir():
        if path.is_file():
            path.unlink()
            removed += 1
    return removed


def execute_cleanup(*, purge_backups: bool) -> tuple[list[tuple[str, int]], int]:
    inspector = inspect(engine)
    removed_counts: list[tuple[str, int]] = []

    db = SessionLocal()
    try:
        for table_name, model in DELETE_ORDER:
            if not inspector.has_table(table_name):
                continue
            current = count_rows(db, model)
            if current:
                db.execute(text(f"DELETE FROM {table_name}"))
            removed_counts.append((table_name, current))

        db.execute(
            text(
                "UPDATE usuarios "
                "SET failed_login_attempts = 0, "
                "locked_until = NULL, "
                "last_failed_login_at = NULL, "
                "last_login_at = NULL"
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    removed_files = purge_backup_files() if purge_backups else 0
    return removed_counts, removed_files


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Prepara una base vacía para despliegue: conserva usuarios y catálogos mínimos, "
            "pero elimina procesos, entidades, alertas, auditoría y configuraciones operativas."
        )
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Ejecuta la limpieza. Sin este parámetro solo muestra el resumen previo.",
    )
    parser.add_argument(
        "--purge-backup-files",
        action="store_true",
        help="También elimina los archivos físicos de respaldo en storage/backups.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        summary = build_summary(db)
    finally:
        db.close()

    print("Resumen actual de la base:")
    for name, total in summary:
        print(f"- {name}: {total}")

    print("\nSe conservarán:")
    print("- usuarios")
    print("- tipos_proceso")
    print("- estados_proceso")
    print("\nSe limpiarán:")
    print("- procesos y tablas específicas por módulo")
    print("- entidades afectadas")
    print("- observaciones")
    print("- historial de auditoría")
    print("- notificaciones y reglas de correo")
    print("- configuraciones de correo y respaldos")
    print("- bloqueos e historial de login de usuarios")
    if args.purge_backup_files:
        print("- archivos físicos de respaldo")

    if not args.execute:
        print("\nModo simulación. No se hizo ningún cambio.")
        print("Para ejecutar de verdad usa: python scripts/prepare_empty_deployment.py --execute")
        return

    removed_counts, removed_files = execute_cleanup(purge_backups=args.purge_backup_files)
    print("\nLimpieza completada.")
    for name, total in removed_counts:
        print(f"- {name}: {total} eliminado(s)")
    print("- usuarios: conservados")
    print("- tipos_proceso: conservados")
    print("- estados_proceso: conservados")
    if args.purge_backup_files:
        print(f"- archivos de respaldo eliminados: {removed_files}")


if __name__ == "__main__":
    main()
