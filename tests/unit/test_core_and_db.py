"""Unit tests for config loader, SQLite WAL migrations, hot backups, crash recovery, and redactor."""

from __future__ import annotations

import os
import stat
import sqlite3
from pathlib import Path

import pytest

from app.core.config import load_settings
from app.database.connection import check_integrity, connect_sqlite
from app.database.migrator import MigrationError, backup_database, run_migrations
from app.database.recovery import apply_retention, reconcile_after_restart
from app.security.redactor import REDACTED, redact_data, redact_text


def test_load_settings_precedence(tmp_path: Path) -> None:
    default_toml = tmp_path / "default.toml"
    default_toml.write_text('[server]\nhost = "127.0.0.1"\nport = 8765\n', encoding="utf-8")
    user_toml = tmp_path / "user.toml"
    user_toml.write_text("[server]\nport = 9001\n", encoding="utf-8")

    cfg = load_settings(default_path=default_toml, user_path=user_toml, env={"TERMUX_CC_PORT": "9123"})
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 9123
    assert "127.0.0.1:9123" in cfg.allowed_host_headers


def test_sqlite_wal_permissions_and_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "db" / "test.db"
    backup_dir = tmp_path / "db" / "backups"
    conn = connect_sqlite(db_path)
    try:
        jm = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert jm.lower() == "wal"
        assert fk == 1

        applied = run_migrations(conn, db_path, backup_dir)
        assert "0001_initial.sql" in applied
        # Second run is idempotent
        assert run_migrations(conn, db_path, backup_dir) == []

        ok, msgs = check_integrity(conn)
        assert ok is True and msgs == ["ok"]

        dir_mode = stat.S_IMODE(os.stat(db_path.parent).st_mode)
        file_mode = stat.S_IMODE(os.stat(db_path).st_mode)
        assert dir_mode == 0o700
        assert file_mode == 0o600

        # Hot backup test
        bkp = backup_database(db_path, backup_dir, label="unit", max_backups=2)
        assert bkp.is_file()
        bkp_conn = sqlite3.connect(str(bkp))
        assert check_integrity(bkp_conn)[0] is True
        bkp_conn.close()
    finally:
        conn.close()


def test_migration_checksum_drift_rejected(tmp_path: Path) -> None:
    mig_dir = tmp_path / "migs"
    mig_dir.mkdir()
    mig_file = mig_dir / "0001_init.sql"
    mig_file.write_text("CREATE TABLE sample (id INTEGER PRIMARY KEY);", encoding="utf-8")

    db_path = tmp_path / "data" / "app.db"
    backup_dir = tmp_path / "data" / "backups"
    conn = connect_sqlite(db_path)
    try:
        assert run_migrations(conn, db_path, backup_dir, migrations_dir=mig_dir) == ["0001_init.sql"]
        # Tamper with already-applied migration
        mig_file.write_text("CREATE TABLE sample (id INTEGER PRIMARY KEY, x TEXT);", encoding="utf-8")
        with pytest.raises(MigrationError, match="Checksum drift"):
            run_migrations(conn, db_path, backup_dir, migrations_dir=mig_dir)
    finally:
        conn.close()


def test_crash_reconciliation_and_retention(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "app.db"
    backup_dir = tmp_path / "data" / "backups"
    conn = connect_sqlite(db_path)
    try:
        run_migrations(conn, db_path, backup_dir)
        conn.execute(
            "INSERT INTO paired_devices (id, device_name, client_type, token_hash, created_at, last_seen_at) VALUES ('dev1','p','android','h1','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO terminal_sessions (id, device_id, title, cwd, pid, status, created_at) VALUES ('pty1','dev1','s','/tmp',999999,'active','2026-01-01T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO job_runs (id, module, operation_id, status, started_at) VALUES ('job1','projects','run','running','2026-01-01T00:00:00+00:00')"
        )
        conn.commit()

        report = reconcile_after_restart(conn)
        assert report["terminated_ptys"] == 1
        assert report["interrupted_jobs"] == 1
        assert conn.execute("SELECT status FROM terminal_sessions WHERE id='pty1'").fetchone()[0] == "terminated_unexpectedly"
        assert conn.execute("SELECT status FROM job_runs WHERE id='job1'").fetchone()[0] == "interrupted"
        assert conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 1

        # Retention pruning test
        for i in range(5):
            conn.execute(
                "INSERT INTO command_audit_logs (request_id, module, operation_id, policy_tier, args_redacted_json, status, created_at) VALUES (?, 'core', 'op', 'read_only', '{}', 'ok', '2026-12-24T00:00:00+00:00')",
                (f"r{i}",),
            )
        conn.commit()
        pruned = apply_retention(conn, audit_max_rows=2, notifications_max_rows=10)
        assert pruned["pruned_audit_logs"] == 3
        assert conn.execute("SELECT COUNT(*) FROM command_audit_logs").fetchone()[0] == 2
    finally:
        conn.close()


def test_secret_redactor_scrubs_keys_and_dicts() -> None:
    sample = (
        "GEMINI_API_KEY=AIzaSyTESTFAKEKEY1234567890ABCDEFGHIJ "
        "token=ghp_1234567890abcdef1234567890abcdef "
        "Authorization: Bearer tcc_super_secret_token_value_123456"
    )
    cleaned, count = redact_text(sample)
    assert count >= 3
    assert "AIzaSyTESTFAKEKEY" not in cleaned
    assert "ghp_1234567890" not in cleaned
    assert "tcc_super_secret_token" not in cleaned
    assert REDACTED in cleaned

    nested, n_count = redact_data({"password": "my-secret-password", "nested": {"safe": "hello", "api_key": "xyz987654"}})
    assert n_count >= 2
    assert nested["password"] == REDACTED
    assert nested["nested"]["api_key"] == REDACTED
    assert nested["nested"]["safe"] == "hello"
