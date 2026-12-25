"""SQLite connection helpers with WAL mode, strict permissions, and integrity checks."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path


def ensure_private_dir(path: Path) -> None:
    """Create directory if missing and enforce 0700 permissions on POSIX."""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        # Non-POSIX or restricted filesystem mount
        pass


def enforce_private_file(path: Path) -> None:
    """Enforce 0600 permissions on sensitive database/config files."""
    if path.exists():
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def connect_sqlite(db_path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Open a configured SQLite connection with WAL mode and foreign keys enabled."""
    if not readonly:
        ensure_private_dir(db_path.parent)
        conn = sqlite3.connect(str(db_path), timeout=5.0, check_same_thread=False)
        enforce_private_file(db_path)
    else:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0, check_same_thread=False)

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    if not readonly:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def check_integrity(conn: sqlite3.Connection) -> tuple[bool, list[str]]:
    """Run PRAGMA integrity_check and return (is_ok, messages)."""
    rows = conn.execute("PRAGMA integrity_check;").fetchall()
    messages = [str(r[0]) for r in rows]
    is_ok = len(messages) == 1 and messages[0].lower() == "ok"
    return is_ok, messages
