from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.db.base import Base
from app.db.runtime_schema import ensure_runtime_schema
from app.models import EstadoProceso, TipoProceso, Usuario


@dataclass
class Snapshot:
    tipos: list[TipoProceso]
    estados: list[EstadoProceso]
    usuarios: list[Usuario]


def validate_database_name(name: str) -> str:
    normalized = (name or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", normalized):
        raise ValueError("El nombre de la base solo puede contener letras, números y guion bajo.")
    return normalized


def clone_model(instance, model_cls):
    values = {}
    for column in model_cls.__table__.columns:
        if column.name == "id":
            values[column.name] = getattr(instance, column.name)
            continue
        values[column.name] = getattr(instance, column.name)
    return model_cls(**values)


def source_snapshot(source_session: Session) -> Snapshot:
    tipos = source_session.scalars(select(TipoProceso).order_by(TipoProceso.id.asc())).all()
    estados = source_session.scalars(select(EstadoProceso).order_by(EstadoProceso.id.asc())).all()
    usuarios = source_session.scalars(select(Usuario).order_by(Usuario.id.asc())).all()
    return Snapshot(tipos=tipos, estados=estados, usuarios=usuarios)


def server_url(url: URL) -> URL:
    return url.set(database="mysql")


def create_database(url: URL, *, replace: bool) -> None:
    db_name = validate_database_name(str(url.database or ""))
    admin_engine = create_engine(server_url(url))
    try:
        with admin_engine.begin() as conn:
            if replace:
                conn.execute(text(f"DROP DATABASE IF EXISTS `{db_name}`"))
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
    finally:
        admin_engine.dispose()


def build_target_engine(url: URL):
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        echo=False,
    )


def populate_target(snapshot: Snapshot, target_session_factory: sessionmaker[Session]) -> None:
    session = target_session_factory()
    try:
        for tipo in snapshot.tipos:
            session.add(clone_model(tipo, TipoProceso))
        for estado in snapshot.estados:
            session.add(clone_model(estado, EstadoProceso))
        session.flush()

        for usuario in snapshot.usuarios:
            cloned = clone_model(usuario, Usuario)
            cloned.failed_login_attempts = 0
            cloned.locked_until = None
            cloned.last_failed_login_at = None
            cloned.last_login_at = None
            session.add(cloned)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def summarize_target(target_session_factory: sessionmaker[Session]) -> dict[str, int]:
    session = target_session_factory()
    try:
        return {
            "tipos_proceso": int(session.scalar(select(func.count()).select_from(TipoProceso)) or 0),
            "estados_proceso": int(session.scalar(select(func.count()).select_from(EstadoProceso)) or 0),
            "usuarios": int(session.scalar(select(func.count()).select_from(Usuario)) or 0),
        }
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Crea una base nueva para despliegue, vacía de información operativa, "
            "pero conservando tipos de proceso, estados y usuarios."
        )
    )
    parser.add_argument(
        "--database-name",
        required=True,
        help="Nombre de la base nueva que se va a crear.",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Si la base ya existe, la elimina y la vuelve a crear.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Ejecuta la creación. Sin este parámetro solo muestra lo que haría.",
    )
    args = parser.parse_args()

    settings = get_settings()
    source_url = make_url(settings.database_url)
    target_name = validate_database_name(args.database_name)
    target_url = source_url.set(database=target_name)

    source_engine = build_target_engine(source_url)
    source_session_factory = sessionmaker(bind=source_engine, autoflush=False, autocommit=False, class_=Session)
    source_session = source_session_factory()
    try:
        snapshot = source_snapshot(source_session)
    finally:
        source_session.close()
        source_engine.dispose()

    print("Base fuente:", source_url.database)
    print("Base destino:", target_name)
    print("Se copiarán:")
    print(f"- tipos_proceso: {len(snapshot.tipos)}")
    print(f"- estados_proceso: {len(snapshot.estados)}")
    print(f"- usuarios: {len(snapshot.usuarios)}")
    print("No se copiarán procesos, entidades, auditoría, alertas ni configuraciones operativas.")

    if not args.execute:
        print("\nModo simulación. No se creó ninguna base.")
        print(
            "Para ejecutar de verdad usa: "
            f"python scripts/create_clean_deployment_db.py --database-name {target_name} --execute"
        )
        return

    create_database(target_url, replace=args.replace)
    target_engine = build_target_engine(target_url)
    try:
        Base.metadata.create_all(bind=target_engine)
        ensure_runtime_schema(target_engine)
        target_session_factory = sessionmaker(
            bind=target_engine,
            autoflush=False,
            autocommit=False,
            class_=Session,
        )
        populate_target(snapshot, target_session_factory)
        summary = summarize_target(target_session_factory)
    finally:
        target_engine.dispose()

    print("\nBase limpia creada correctamente.")
    print(f"- base destino: {target_name}")
    print(f"- tipos_proceso: {summary['tipos_proceso']}")
    print(f"- estados_proceso: {summary['estados_proceso']}")
    print(f"- usuarios: {summary['usuarios']}")


if __name__ == "__main__":
    main()
