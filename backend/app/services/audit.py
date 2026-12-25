"""Audit logging and notification writer with mandatory secret redaction."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from ..security.redactor import redact_data, redact_text


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditService:
    """Writes redacted audit records and user-facing notifications into SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def log_command(
        self,
        *,
        request_id: str,
        device_id: str | None,
        module: str,
        operation_id: str,
        policy_tier: str,
        args: dict[str, Any],
        status: str,
        approval_id: str | None = None,
        exit_code: int | None = None,
        duration_ms: int = 0,
        output_excerpt: str | None = None,
    ) -> int:
        redacted_args, _ = redact_data(args)
        redacted_excerpt = None
        if output_excerpt is not None:
            text, _ = redact_text(output_excerpt[:4096])
            redacted_excerpt = text

        cur = self._conn.execute(
            """
            INSERT INTO command_audit_logs (
                request_id, device_id, module, operation_id, policy_tier,
                args_redacted_json, approval_id, exit_code, duration_ms,
                status, output_excerpt_redacted, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                device_id,
                module,
                operation_id,
                policy_tier,
                json.dumps(redacted_args, sort_keys=True, ensure_ascii=True),
                approval_id,
                exit_code,
                int(duration_ms),
                status,
                redacted_excerpt,
                _utc_now(),
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid or 0)

    def notify(
        self,
        *,
        level: str,
        module: str,
        title: str,
        message: str,
        related_job_id: str | None = None,
    ) -> dict[str, Any]:
        safe_title, _ = redact_text(title)
        safe_msg, _ = redact_text(message)
        nid = f"ntf_{uuid.uuid4().hex[:16]}"
        created = _utc_now()
        self._conn.execute(
            """
            INSERT INTO notifications (id, level, module, title, message_redacted, related_job_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (nid, level, module, safe_title, safe_msg, related_job_id, created),
        )
        self._conn.commit()
        return {
            "id": nid,
            "level": level,
            "module": module,
            "title": safe_title,
            "message": safe_msg,
            "related_job_id": related_job_id,
            "created_at": created,
        }

    def recent_activity(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT id, request_id, device_id, module, operation_id, policy_tier,
                   exit_code, duration_ms, status, created_at
            FROM command_audit_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (max(1, min(limit, 100)),),
        ).fetchall()
        return [dict(r) for r in rows]
