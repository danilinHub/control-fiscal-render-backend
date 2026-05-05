#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.db.session import SessionLocal
from app.services.alerts.process_alerts import ProcessAlertsService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Consulta alertas de vencimiento para procesos."
    )
    parser.add_argument("--dias", type=int, default=30)
    parser.add_argument("--critico-dias", type=int, default=7)
    parser.add_argument("--limite", type=int, default=100)
    parser.add_argument("--sin-vencidos", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    db = SessionLocal()
    try:
        service = ProcessAlertsService()
        result = service.build_process_alerts(
            db=db,
            window_days=args.dias,
            critical_days=args.critico_dias,
            limit=args.limite,
            include_overdue=not args.sin_vencidos,
        )
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
