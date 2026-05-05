#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.db.session import SessionLocal
from app.services.imports.hallazgos import HallazgosImportService, ImportValidationError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Valida o importa manualmente el Excel de Hallazgos."
    )
    parser.add_argument(
        "action",
        choices=["validate", "commit"],
        help="Operacion a ejecutar sobre el archivo Excel.",
    )
    parser.add_argument(
        "file",
        help="Ruta del archivo .xlsx a validar o importar.",
    )
    parser.add_argument(
        "--usuario-id",
        type=int,
        default=1,
        help="Usuario que ejecuta la importacion.",
    )
    parser.add_argument(
        "--overwrite-observations",
        action="store_true",
        help="Sobrescribe observaciones existentes en procesos.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    file_path = Path(args.file).expanduser().resolve()
    if not file_path.exists():
        print(json.dumps({"error": f"No existe el archivo: {file_path}"}, ensure_ascii=False, indent=2))
        return 1

    service = HallazgosImportService()

    if args.action == "validate":
        result = service.validate(
            filename=file_path.name,
            file_content=file_path.read_bytes(),
        )
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0

    db = SessionLocal()
    try:
        result = service.commit(
            db=db,
            filename=file_path.name,
            file_content=file_path.read_bytes(),
            usuario_id=args.usuario_id,
            overwrite_observations=args.overwrite_observations,
        )
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0
    except ImportValidationError as exc:
        print(json.dumps(exc.response.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
