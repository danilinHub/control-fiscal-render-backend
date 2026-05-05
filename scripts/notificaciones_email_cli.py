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
from app.services.alerts.email_notifications import EmailNotificationsService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Administra notificaciones por correo del sistema.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="Lista notificaciones registradas.")
    list_parser.add_argument("--estado", default=None)
    list_parser.add_argument("--limite", type=int, default=25)

    prepare_parser = subparsers.add_parser("prepare", help="Genera correos pendientes desde alertas.")
    prepare_parser.add_argument("--dias", type=int, default=30)
    prepare_parser.add_argument("--critico-dias", type=int, default=7)
    prepare_parser.add_argument("--limite-alertas", type=int, default=200)
    prepare_parser.add_argument("--incluir-vencidos", action="store_true")
    prepare_parser.add_argument("--solo-criticas", action="store_true")
    prepare_parser.add_argument("--destinatario", default=None)

    send_parser = subparsers.add_parser("send", help="Envía correos pendientes.")
    send_parser.add_argument("--limite", type=int, default=25)
    send_parser.add_argument("--real", action="store_true", help="Envía de verdad; por defecto simula.")
    send_parser.add_argument("--sin-error", action="store_true", help="No reintenta correos en error.")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    service = EmailNotificationsService()

    db = SessionLocal()
    try:
        if args.command == "list":
            result = service.list_notifications(db=db, estado=args.estado, limite=args.limite)
        elif args.command == "prepare":
            result = service.prepare_notifications(
                db=db,
                window_days=args.dias,
                critical_days=args.critico_dias,
                include_overdue=bool(args.incluir_vencidos),
                only_critical=bool(args.solo_criticas),
                limit_alerts=args.limite_alertas,
                recipient_override=args.destinatario,
            )
        else:
            result = service.send_notifications(
                db=db,
                limit=args.limite,
                dry_run=not args.real,
                include_error=not args.sin_error,
                actor_user_id=None,
            )

        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
