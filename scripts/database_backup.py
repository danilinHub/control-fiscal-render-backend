from __future__ import annotations

import argparse
import json

from app.db.session import SessionLocal
from app.services.backups import DatabaseBackupService


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera un respaldo comprimido de la base control_fiscal.")
    parser.add_argument("--actor-user-id", type=int, default=None, help="Usuario que dispara el respaldo.")
    parser.add_argument(
        "--triggered-by",
        default="manual",
        choices=["manual", "automatico"],
        help="Origen del respaldo.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    service = DatabaseBackupService()
    try:
        result = service.create_backup(
            db=db,
            actor_user_id=args.actor_user_id,
            triggered_by=args.triggered_by,
        )
        print(
            json.dumps(
                {
                    "message": result.message,
                    "filename": result.file.filename,
                    "size": result.file.size_label,
                    "removed_files": result.removed_files,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
