"""Forward-only versioned SQLite migration runner with hot pre-migration backups."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .connection import check_integrity, enforce_private_file, ensure_private_dir

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


class MigrationError(RuntimeError):
    """Raised when DB integrity fails or a migration checksum drifts."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            checksum_sha256 TEXT NOT NULL,
            applied_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def backup_database(
    db_path: Path,
    backup_dir: Path,
    *,
    label: str = "manual",
    max_backups: int = 5,
) -> Path:
    """Create a consistent hot backup via SQLite's online backup API and prune old snapshots."""
    ensure_private_dir(backup_dir)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_path = backup_dir / f"{label}_{timestamp}.db"

    src = sqlite3.connect(str(db_path), timeout=5.0)
    dst = sqlite3.connect(str(dest_path), timeout=5.0)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    enforce_private_file(dest_path)

    # Prune older backups, keeping the newest max_backups files
    if max_backups > 0:
        backups = sorted(
            (p for p in backup_dir.glob("*.db") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for stale in backups[max_backups:]:
            try:
                stale.unlink()
            except OSError:
                pass

    return dest_path


def discover_migrations(migrations_dir: Path = MIGRATIONS_DIR) -> list[tuple[int, str, Path, str]]:
    """Return sorted list of (version, name, path, sha256_checksum)."""
    items: list[tuple[int, str, Path, str]] = []
    for sql_file in sorted(migrations_dir.glob("*.sql")):
        prefix, _, _ = sql_file.stem.partition("_")
        if not prefix.isdigit():
            continue
        version = int(prefix)
        digest = hashlib.sha256(sql_file.read_bytes()).hexdigest()
        items.append((version, sql_file.name, sql_file, digest))
    items.sort(key=lambda t: t[0])
    return items


def run_migrations(
    conn: sqlite3.Connection,
    db_path: Path,
    backup_dir: Path,
    *,
    migrations_dir: Path = MIGRATIONS_DIR,
    max_backups: int = 5,
) -> list[str]:
    """Verify DB integrity, backup before pending changes, and apply forward-only SQL migrations."""
    is_ok, messages = check_integrity(conn)
    if not is_ok:
        raise MigrationError(f"SQLite integrity check failed: {messages}")

    _ensure_migrations_table(conn)

    applied_rows = conn.execute(
        "SELECT version, name, checksum_sha256 FROM schema_migrations ORDER BY version ASC"
    ).fetchall()
    applied = {int(r["version"]): (str(r["name"]), str(r["checksum_sha256"])) for r in applied_rows}

    discovered = discover_migrations(migrations_dir)
    pending: list[tuple[int, str, Path, str]] = []

    for version, name, path, checksum in discovered:
        if version in applied:
            old_name, old_checksum = applied[version]
            if old_checksum != checksum:
                raise MigrationError(
                    f"Checksum drift for migration {version} ({old_name}): "
                    f"expected {old_checksum}, found {checksum}"
                )
        else:
            pending.append((version, name, path, checksum))

    if not pending:
        return []

    # Create hot pre-migration backup when upgrading an existing populated DB
    if applied and db_path.exists() and db_path.stat().st_size > 0:
        first_ver = pending[0][0]
        backup_database(
            db_path,
            backup_dir,
            label=f"pre_mig_v{first_ver:04d}",
            max_backups=max_backups,
        )

    applied_names: list[str] = []
    for version, name, path, checksum in pending:
        sql_script = path.read_text(encoding="utf-8")
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.executescript(sql_script)
            # executescript commits implicitly in Python sqlite3, so record migration immediately
            conn.execute(
                """
                INSERT INTO schema_migrations (version, name, checksum_sha256, applied_at)
                VALUES (?, ?, ?, ?)
                """,
                (version, name, checksum, _utc_now()),
            )
            conn.commit()
            applied_names.append(name)
        except Exception:
            conn.rollback()
            raise

    return applied_names
