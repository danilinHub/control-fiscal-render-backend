from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect, select, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models import Usuario


def ensure_password_hash_column() -> None:
    with engine.begin() as conn:
        columns = {column["name"] for column in inspect(conn).get_columns("usuarios")}
        if "password_hash" not in columns:
            conn.execute(text("ALTER TABLE usuarios ADD COLUMN password_hash VARCHAR(255) NULL"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Crear o actualizar la contraseña de un usuario.")
    parser.add_argument("--email", required=True, help="Correo del usuario.")
    parser.add_argument("--password", required=True, help="Nueva contraseña.")
    parser.add_argument("--name", help="Nombre del usuario si se crea por primera vez.")
    parser.add_argument("--role", default="USUARIO", help="Rol del usuario si se crea por primera vez.")
    args = parser.parse_args()

    ensure_password_hash_column()

    db = SessionLocal()
    try:
        email = args.email.strip().lower()
        user = db.scalar(select(Usuario).where(Usuario.email == email))
        if user is None:
            user = Usuario(
                nombre=(args.name or email).strip(),
                email=email,
                rol=(args.role or "USUARIO").strip(),
                activo=True,
                password_hash=hash_password(args.password),
            )
            db.add(user)
            action = "creado"
        else:
            user.password_hash = hash_password(args.password)
            if args.name:
                user.nombre = args.name.strip()
            if args.role:
                user.rol = args.role.strip()
            user.activo = True
            action = "actualizado"

        db.commit()
        print(f"Usuario {action}: {email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
