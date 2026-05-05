from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db.session import SessionLocal
from app.services.entities import EntityManagementService


def main() -> None:
    db = SessionLocal()
    service = EntityManagementService()
    try:
        created, updated = service.seed_base_entities(db)
        print(
            {
                "ok": True,
                "created": created,
                "updated": updated,
            }
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
