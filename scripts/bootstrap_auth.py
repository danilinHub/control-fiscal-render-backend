from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import inspect, select, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models import Usuario


ADMIN_EMAIL = "admin@controlfiscal.local"
ADMIN_PASSWORD = "Admin12345!"


def ensure_password_hash_column() -> None:
    with engine.begin() as conn:
        columns = {column["name"] for column in inspect(conn).get_columns("usuarios")}
        if "password_hash" not in columns:
            conn.execute(text("ALTER TABLE usuarios ADD COLUMN password_hash VARCHAR(255) NULL"))


def main() -> None:
    ensure_password_hash_column()

    db = SessionLocal()
    try:
        admin = db.scalar(select(Usuario).where(Usuario.email == ADMIN_EMAIL))
        if admin is None:
            admin = Usuario(
                nombre="Administrador del sistema",
                email=ADMIN_EMAIL,
                rol="ADMIN",
                activo=True,
                password_hash=hash_password(ADMIN_PASSWORD),
            )
            db.add(admin)
        else:
            admin.rol = "ADMIN"
            admin.activo = True
            if not admin.password_hash:
                admin.password_hash = hash_password(ADMIN_PASSWORD)

        db.commit()

        print("Login inicial listo.")
        print(f"ADMIN: {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
