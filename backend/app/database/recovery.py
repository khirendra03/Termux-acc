"""Startup crash reconciliation and retention cleanup for SQLite state."""

from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _pid_alive(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def reconcile_after_restart(conn: sqlite3.Connection) -> dict[str, int]:
    """Mark interrupted jobs/PTYs and prune expired ephemeral auth records."""
    now = _utc_now()
    now_iso = now.isoformat()

    # 1. Mark stale active terminal sessions whose PIDs are gone
    dead_ptys = 0
    active_sessions = conn.execute(
        "SELECT id, pid FROM terminal_sessions WHERE status = 'active'"
    ).fetchall()
    for row in active_sessions:
        if not _pid_alive(row["pid"]):
            conn.execute(
                "UPDATE terminal_sessions SET status = 'terminated_unexpectedly', closed_at = ? WHERE id = ?",
                (now_iso, row["id"]),
            )
            dead_ptys += 1

    # 2. Mark running job_runs as interrupted and record a recovery notification
    cur_jobs = conn.execute(
        "UPDATE job_runs SET status = 'interrupted', finished_at = ? WHERE status = 'running'",
        (now_iso,),
    )
    interrupted_jobs = cur_jobs.rowcount if cur_jobs.rowcount > 0 else 0

    if interrupted_jobs > 0 or dead_ptys > 0:
        conn.execute(
            """
            INSERT INTO notifications (id, level, module, title, message_redacted, created_at)
            VALUES (?, 'warning', 'system', 'Recovered from unexpected stop', ?, ?)
            """,
            (
                f"ntf_{uuid.uuid4().hex[:16]}",
                f"Marked {interrupted_jobs} running job(s) interrupted and {dead_ptys} PTY session(s) terminated after restart.",
                now_iso,
            ),
        )

    # 3. Expire stale pending approvals
    cur_apr = conn.execute(
        "UPDATE approval_requests SET status = 'expired' WHERE status IN ('pending', 'approved') AND expires_at < ?",
        (now_iso,),
    )
    expired_approvals = cur_apr.rowcount if cur_apr.rowcount > 0 else 0

    # 4. Purge expired pairing codes and WS tickets older than 5 minutes past expiry
    cutoff_iso = (now - timedelta(minutes=5)).isoformat()
    cur_pair = conn.execute("DELETE FROM pairing_codes WHERE expires_at < ?", (cutoff_iso,))
    cur_ws = conn.execute("DELETE FROM ws_tickets WHERE expires_at < ?", (cutoff_iso,))

    conn.commit()
    return {
        "terminated_ptys": dead_ptys,
        "interrupted_jobs": interrupted_jobs,
        "expired_approvals": expired_approvals,
        "purged_pairing_codes": cur_pair.rowcount if cur_pair.rowcount > 0 else 0,
        "purged_ws_tickets": cur_ws.rowcount if cur_ws.rowcount > 0 else 0,
    }


def apply_retention(
    conn: sqlite3.Connection,
    *,
    audit_max_days: int = 90,
    audit_max_rows: int = 20_000,
    notifications_max_days: int = 30,
    notifications_max_rows: int = 5_000,
) -> dict[str, int]:
    """Prune old audit logs and notifications per configured retention limits."""
    now = _utc_now()
    audit_cutoff = (now - timedelta(days=audit_max_days)).isoformat()
    notif_cutoff = (now - timedelta(days=notifications_max_days)).isoformat()

    c1 = conn.execute("DELETE FROM command_audit_logs WHERE created_at < ?", (audit_cutoff,)).rowcount
    c2 = conn.execute(
        """
        DELETE FROM command_audit_logs WHERE id NOT IN (
            SELECT id FROM command_audit_logs ORDER BY id DESC LIMIT ?
        )
        """,
        (audit_max_rows,),
    ).rowcount

    n1 = conn.execute("DELETE FROM notifications WHERE created_at < ?", (notif_cutoff,)).rowcount
    n2 = conn.execute(
        """
        DELETE FROM notifications WHERE id NOT IN (
            SELECT id FROM notifications ORDER BY created_at DESC LIMIT ?
        )
        """,
        (notifications_max_rows,),
    ).rowcount

    conn.commit()
    return {
        "pruned_audit_logs": max(0, c1) + max(0, c2),
        "pruned_notifications": max(0, n1) + max(0, n2),
    }
