"""Local CLI (`termux-cc`) for pairing, DB health checks, backups, and running the server."""

from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from app.core.config import load_settings
from app.database.connection import check_integrity, connect_sqlite
from app.database.migrator import backup_database, run_migrations
from app.security.auth import AuthService


def cmd_pair(_args: argparse.Namespace) -> int:
    cfg = load_settings()
    conn = connect_sqlite(cfg.db_path)
    try:
        run_migrations(conn, cfg.db_path, cfg.backup_dir, max_backups=cfg.max_backups)
        auth = AuthService(
            conn,
            pairing_code_length=cfg.pairing_code_length,
            pairing_code_ttl_seconds=cfg.pairing_code_ttl_seconds,
            pairing_max_attempts=cfg.pairing_max_attempts,
            ws_ticket_ttl_seconds=cfg.ws_ticket_ttl_seconds,
            rate_limit_pair_per_minute=cfg.rate_limit_pair_per_minute,
        )
        code, expires_at = auth.create_pairing_code()
        print("Termux AI Command Center — One-Time Pairing Code")
        print(f"  Code:       {code}")
        print(f"  Expires at: {expires_at}")
        print(f"  Endpoint:   http://{cfg.host}:{cfg.port}/api/v1/auth/pair")
        return 0
    finally:
        conn.close()


def cmd_check_db(_args: argparse.Namespace) -> int:
    cfg = load_settings()
    conn = connect_sqlite(cfg.db_path)
    try:
        applied = run_migrations(conn, cfg.db_path, cfg.backup_dir, max_backups=cfg.max_backups)
        ok, messages = check_integrity(conn)
        print(json.dumps({"db_path": str(cfg.db_path), "integrity_ok": ok, "messages": messages, "applied": applied}, indent=2))
        return 0 if ok else 1
    finally:
        conn.close()


def cmd_backup_db(_args: argparse.Namespace) -> int:
    cfg = load_settings()
    if not cfg.db_path.exists():
        print("Database file does not exist yet.", file=sys.stderr)
        return 1
    dest = backup_database(cfg.db_path, cfg.backup_dir, label="manual", max_backups=cfg.max_backups)
    print(f"Backup created: {dest}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    cfg = load_settings()
    host = args.host or cfg.host
    port = args.port or cfg.port
    if host not in {"127.0.0.1", "localhost"} and not args.allow_non_loopback:
        print(
            "Refusing to bind beyond localhost without --allow-non-loopback (security invariant).",
            file=sys.stderr,
        )
        return 2
    uvicorn.run("app.main:app", host=host, port=port, workers=1, log_level=args.log_level)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="termux-cc", description="Termux AI Command Center local CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("pair", help="Generate a short-lived one-time pairing code")
    sub.add_parser("check-db", help="Run SQLite migrations and integrity check")
    sub.add_parser("backup-db", help="Create a hot SQLite backup snapshot")

    p_serve = sub.add_parser("serve", help="Run the loopback FastAPI backend")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("--log-level", default="info")
    p_serve.add_argument("--allow-non-loopback", action="store_true")

    parsed = parser.parse_args(argv)
    dispatch = {
        "pair": cmd_pair,
        "check-db": cmd_check_db,
        "backup-db": cmd_backup_db,
        "serve": cmd_serve,
    }
    return dispatch[parsed.command](parsed)


if __name__ == "__main__":
    raise SystemExit(main())
