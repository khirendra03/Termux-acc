"""Three-tier execution policy engine, approval binding, and suspicious command heuristics."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from ..core.errors import AppError


class PolicyTier(str, Enum):
    READ_ONLY = "read_only"
    CONTROLLED = "controlled"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class OperationSpec:
    operation_id: str
    module: str
    policy_tier: PolicyTier
    description: str
    impact_summary: str
    confirmation_phrase: str | None = None


_SUSPICIOUS_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("pipe_to_shell", "critical", re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sh|bash|zsh)\b", re.IGNORECASE)),
    ("destructive_rm", "critical", re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f\b|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r\b")),
    ("chmod_world_writable", "high", re.compile(r"\bchmod\s+(?:-R\s+)?777\b")),
    ("eval_exec", "high", re.compile(r"\b(?:eval|exec)\s*\(|\bpython[3]?\s+-c\b")),
    ("ssh_or_rc_touch", "high", re.compile(r"(?:\.ssh/|authorized_keys|\.bashrc|\.profile)")),
    ("credential_dump", "high", re.compile(r"\b(?:printenv|env\s*$|\bcat\s+[^\n]*\.env)\b", re.IGNORECASE)),
    ("git_destructive", "high", re.compile(r"\bgit\s+(?:push\s+--force|push\s+-f|reset\s+--hard|clean\s+-fd|branch\s+-D)\b")),
    ("raw_disk_dd", "critical", re.compile(r"\bdd\s+if=|\btruncate\s+-s\s+0\b")),
)


def inspect_suspicious_command(command_text: str) -> list[dict[str, str]]:
    """Return warning findings for potentially dangerous shell command text (proposals/templates)."""
    findings: list[dict[str, str]] = []
    if not command_text:
        return findings
    for rule_id, severity, pattern in _SUSPICIOUS_PATTERNS:
        if pattern.search(command_text):
            findings.append({"rule_id": rule_id, "severity": severity, "pattern": pattern.pattern})
    return findings


def canonical_args_json(args: dict[str, Any]) -> str:
    return json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def hash_canonical_args(operation_id: str, args: dict[str, Any]) -> tuple[str, str]:
    canon = canonical_args_json(args)
    payload = f"{operation_id}:{canon}".encode("utf-8")
    return canon, hashlib.sha256(payload).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ApprovalService:
    """Manages argument-bound, single-use approvals for Controlled and Restricted operations."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        approval_ttl_seconds: int = 120,
        require_phrase_for_restricted: bool = True,
    ) -> None:
        self._conn = conn
        self._approval_ttl_seconds = approval_ttl_seconds
        self._require_phrase_for_restricted = require_phrase_for_restricted

    def create_or_require(
        self,
        *,
        device_id: str,
        spec: OperationSpec,
        args: dict[str, Any],
        preview: str,
        approval_id: str | None = None,
    ) -> None:
        """Pass immediately for Read-only; enforce or raise 428 approval requirement otherwise."""
        if spec.policy_tier == PolicyTier.READ_ONLY:
            return

        canon, args_hash = hash_canonical_args(spec.operation_id, args)

        if not approval_id:
            now = _utc_now()
            expires = now + timedelta(seconds=self._approval_ttl_seconds)
            new_id = f"apr_{uuid.uuid4().hex[:16]}"
            phrase = None
            if spec.policy_tier == PolicyTier.RESTRICTED and self._require_phrase_for_restricted:
                phrase = spec.confirmation_phrase or f"CONFIRM {spec.operation_id.upper()}"
            self._conn.execute(
                """
                INSERT INTO approval_requests (
                    id, device_id, operation_id, policy_tier, args_canonical_json, args_sha256,
                    canonical_preview, impact_summary, confirmation_phrase, status, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    new_id,
                    device_id,
                    spec.operation_id,
                    spec.policy_tier.value,
                    canon,
                    args_hash,
                    preview,
                    spec.impact_summary,
                    phrase,
                    expires.isoformat(),
                    now.isoformat(),
                ),
            )
            self._conn.commit()
            raise AppError(
                "APPROVAL_REQUIRED",
                f"Operation '{spec.operation_id}' requires explicit user approval.",
                status_code=428,
                policy_tier=spec.policy_tier.value,
                approval_id=new_id,
                details={
                    "operation_id": spec.operation_id,
                    "canonical_command_preview": preview,
                    "impact_summary": spec.impact_summary,
                    "confirmation_phrase": phrase,
                    "expires_at": expires.isoformat(),
                },
            )

        # Verify existing approval_id matches device, operation, exact args hash, status, and TTL
        now = _utc_now()
        row = self._conn.execute(
            """
            SELECT id, device_id, operation_id, policy_tier, args_sha256, status, expires_at
            FROM approval_requests
            WHERE id = ?
            """,
            (approval_id,),
        ).fetchone()
        if row is None:
            raise AppError("APPROVAL_NOT_FOUND", "Approval request not found.", status_code=403)
        if str(row["device_id"]) != device_id:
            raise AppError("APPROVAL_DEVICE_MISMATCH", "Approval belongs to a different device.", status_code=403)
        if str(row["status"]) == "consumed":
            raise AppError("APPROVAL_REUSED", "Approval token has already been used.", status_code=409)
        if now > datetime.fromisoformat(str(row["expires_at"])):
            self._conn.execute("UPDATE approval_requests SET status = 'expired' WHERE id = ?", (approval_id,))
            self._conn.commit()
            raise AppError("APPROVAL_EXPIRED", "Approval token has expired.", status_code=403)
        if str(row["status"]) != "approved":
            raise AppError(
                "APPROVAL_NOT_CONFIRMED",
                "Approval request has not been confirmed yet.",
                status_code=428,
                policy_tier=spec.policy_tier.value,
                approval_id=approval_id,
            )
        if str(row["operation_id"]) != spec.operation_id or not hmac.compare_digest(str(row["args_sha256"]), args_hash):
            raise AppError(
                "APPROVAL_ARGS_MISMATCH",
                "Approval arguments do not match the requested operation payload.",
                status_code=403,
            )

        cur = self._conn.execute(
            "UPDATE approval_requests SET status = 'consumed', consumed_at = ? WHERE id = ? AND status = 'approved'",
            (now.isoformat(), approval_id),
        )
        self._conn.commit()
        if cur.rowcount != 1:
            raise AppError("APPROVAL_REUSED", "Approval token has already been consumed.", status_code=409)

    def confirm(
        self,
        *,
        approval_id: str,
        device_id: str,
        confirmation_phrase: str | None = None,
    ) -> dict[str, Any]:
        """Confirm a pending approval (requires exact phrase for Restricted tier)."""
        now = _utc_now()
        row = self._conn.execute(
            """
            SELECT id, device_id, operation_id, policy_tier, confirmation_phrase, status, expires_at
            FROM approval_requests
            WHERE id = ?
            """,
            (approval_id,),
        ).fetchone()
        if row is None:
            raise AppError("APPROVAL_NOT_FOUND", "Approval request not found.", status_code=404)
        if str(row["device_id"]) != device_id:
            raise AppError("APPROVAL_DEVICE_MISMATCH", "Cannot confirm approval from a different device.", status_code=403)
        if str(row["status"]) != "pending":
            raise AppError("APPROVAL_INVALID_STATE", f"Approval is in state '{row['status']}'.", status_code=409)
        if now > datetime.fromisoformat(str(row["expires_at"])):
            self._conn.execute("UPDATE approval_requests SET status = 'expired' WHERE id = ?", (approval_id,))
            self._conn.commit()
            raise AppError("APPROVAL_EXPIRED", "Approval request has expired.", status_code=403)

        required_phrase = row["confirmation_phrase"]
        if required_phrase:
            supplied = (confirmation_phrase or "").strip()
            if not hmac.compare_digest(supplied, str(required_phrase)):
                raise AppError(
                    "CONFIRMATION_PHRASE_MISMATCH",
                    "Exact confirmation phrase is required for Restricted operations.",
                    status_code=400,
                    policy_tier=str(row["policy_tier"]),
                    approval_id=approval_id,
                )

        self._conn.execute(
            "UPDATE approval_requests SET status = 'approved', approved_at = ? WHERE id = ?",
            (now.isoformat(), approval_id),
        )
        self._conn.commit()
        return {
            "approval_id": approval_id,
            "operation_id": str(row["operation_id"]),
            "policy_tier": str(row["policy_tier"]),
            "status": "approved",
            "expires_at": str(row["expires_at"]),
        }

    def list_pending(self, device_id: str) -> list[dict[str, Any]]:
        now_iso = _utc_now().isoformat()
        rows = self._conn.execute(
            """
            SELECT id, operation_id, policy_tier, canonical_preview, impact_summary,
                   confirmation_phrase, status, expires_at, created_at
            FROM approval_requests
            WHERE device_id = ? AND status IN ('pending', 'approved') AND expires_at >= ?
            ORDER BY created_at DESC
            """,
            (device_id, now_iso),
        ).fetchall()
        return [dict(r) for r in rows]
