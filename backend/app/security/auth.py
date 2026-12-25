"""Authentication, one-time pairing codes, device tokens, and single-use WS tickets."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..core.errors import AppError

_PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # Base32 without ambiguous 0/O/1/I


def hash_secret(value: str) -> str:
    """Hash a token, pairing code, or WS ticket using SHA-256."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_pairing_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


@dataclass(frozen=True)
class AuthenticatedDevice:
    id: str
    device_name: str
    client_type: str


class RateLimiter:
    """Lightweight sliding-window in-memory rate limiter for pairing endpoints."""

    def __init__(self, max_events: int = 5, window_seconds: int = 60) -> None:
        self._max_events = max_events
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        bucket = self._buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_events:
            raise AppError(
                "RATE_LIMITED",
                "Too many pairing attempts. Please wait before retrying.",
                status_code=429,
            )
        bucket.append(now)


class AuthService:
    """Manages pairing codes, device Bearer tokens, and ephemeral WebSocket tickets."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        pairing_code_length: int = 8,
        pairing_code_ttl_seconds: int = 120,
        pairing_max_attempts: int = 5,
        ws_ticket_ttl_seconds: int = 30,
        rate_limit_pair_per_minute: int = 5,
    ) -> None:
        self._conn = conn
        self._pairing_code_length = pairing_code_length
        self._pairing_code_ttl_seconds = pairing_code_ttl_seconds
        self._pairing_max_attempts = pairing_max_attempts
        self._ws_ticket_ttl_seconds = ws_ticket_ttl_seconds
        self._pair_limiter = RateLimiter(max_events=rate_limit_pair_per_minute, window_seconds=60)

    def create_pairing_code(self) -> tuple[str, str]:
        """Generate a short-lived one-time pairing code. Returns (formatted_code, expires_at_iso)."""
        raw = "".join(secrets.choice(_PAIRING_ALPHABET) for _ in range(self._pairing_code_length))
        formatted = f"{raw[:4]}-{raw[4:]}" if len(raw) == 8 else raw
        now = _utc_now()
        expires = now + timedelta(seconds=self._pairing_code_ttl_seconds)

        # Invalidate previous unconsumed pairing codes so only the newest is valid
        self._conn.execute("UPDATE pairing_codes SET consumed_at = ? WHERE consumed_at IS NULL", (now.isoformat(),))
        self._conn.execute(
            """
            INSERT INTO pairing_codes (id, code_hash, attempts, max_attempts, expires_at, created_at)
            VALUES (?, ?, 0, ?, ?, ?)
            """,
            (
                f"pair_{uuid.uuid4().hex[:12]}",
                hash_secret(raw),
                self._pairing_max_attempts,
                expires.isoformat(),
                now.isoformat(),
            ),
        )
        self._conn.commit()
        return formatted, expires.isoformat()

    def pair_device(
        self,
        pairing_code: str,
        device_name: str,
        client_type: str,
        *,
        client_key: str = "local",
    ) -> tuple[AuthenticatedDevice, str]:
        """Exchange a valid one-time pairing code for a device Bearer token."""
        self._pair_limiter.check_and_record(client_key)

        if client_type not in {"android", "web", "cli"}:
            raise AppError("INVALID_CLIENT_TYPE", "client_type must be android, web, or cli.", status_code=400)

        clean_name = device_name.strip()
        if not clean_name or len(clean_name) > 80:
            raise AppError("INVALID_DEVICE_NAME", "device_name must be 1–80 characters.", status_code=400)

        now = _utc_now()
        row = self._conn.execute(
            """
            SELECT id, code_hash, attempts, max_attempts, expires_at
            FROM pairing_codes
            WHERE consumed_at IS NULL
            ORDER BY created_at DESC
            LIMIT 1
            """
        ).fetchone()

        if row is None:
            raise AppError("PAIRING_CODE_INVALID", "No active pairing code. Run `pair` in Termux.", status_code=401)

        expires_at = datetime.fromisoformat(row["expires_at"])
        if now > expires_at:
            self._conn.execute("UPDATE pairing_codes SET consumed_at = ? WHERE id = ?", (now.isoformat(), row["id"]))
            self._conn.commit()
            raise AppError("PAIRING_CODE_EXPIRED", "Pairing code has expired.", status_code=401)

        normalized = _normalize_pairing_code(pairing_code)
        candidate_hash = hash_secret(normalized)
        if not hmac.compare_digest(candidate_hash, str(row["code_hash"])):
            new_attempts = int(row["attempts"]) + 1
            if new_attempts >= int(row["max_attempts"]):
                self._conn.execute(
                    "UPDATE pairing_codes SET attempts = ?, consumed_at = ? WHERE id = ?",
                    (new_attempts, now.isoformat(), row["id"]),
                )
                self._conn.commit()
                raise AppError(
                    "PAIRING_LOCKED",
                    "Maximum pairing attempts exceeded. Generate a new pairing code in Termux.",
                    status_code=429,
                )
            self._conn.execute(
                "UPDATE pairing_codes SET attempts = ? WHERE id = ?",
                (new_attempts, row["id"]),
            )
            self._conn.commit()
            raise AppError("PAIRING_CODE_INVALID", "Invalid pairing code.", status_code=401)

        # Mark pairing code consumed atomically and issue a device-scoped CSPRNG token
        self._conn.execute("UPDATE pairing_codes SET consumed_at = ? WHERE id = ?", (now.isoformat(), row["id"]))

        device_id = f"dev_{uuid.uuid4().hex[:16]}"
        access_token = f"tcc_{secrets.token_urlsafe(32)}"
        self._conn.execute(
            """
            INSERT INTO paired_devices (id, device_name, client_type, token_hash, created_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (device_id, clean_name, client_type, hash_secret(access_token), now.isoformat(), now.isoformat()),
        )
        self._conn.commit()
        return AuthenticatedDevice(id=device_id, device_name=clean_name, client_type=client_type), access_token

    def verify_bearer_token(self, authorization_header: str) -> AuthenticatedDevice:
        """Validate `Authorization: Bearer <token>` and update last_seen_at."""
        if not authorization_header or not authorization_header.startswith("Bearer "):
            raise AppError("UNAUTHORIZED", "Missing Bearer authentication token.", status_code=401)
        token = authorization_header[7:].strip()
        if len(token) < 20:
            raise AppError("UNAUTHORIZED", "Invalid authentication token.", status_code=401)

        token_hash = hash_secret(token)
        row = self._conn.execute(
            """
            SELECT id, device_name, client_type, revoked_at
            FROM paired_devices
            WHERE token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise AppError("UNAUTHORIZED", "Invalid or revoked device token.", status_code=401)

        self._conn.execute(
            "UPDATE paired_devices SET last_seen_at = ? WHERE id = ?",
            (_utc_now().isoformat(), row["id"]),
        )
        self._conn.commit()
        return AuthenticatedDevice(
            id=str(row["id"]),
            device_name=str(row["device_name"]),
            client_type=str(row["client_type"]),
        )

    def list_devices(self) -> list[dict[str, str | None]]:
        rows = self._conn.execute(
            """
            SELECT id, device_name, client_type, created_at, last_seen_at, revoked_at
            FROM paired_devices
            ORDER BY created_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def revoke_device(self, device_id: str) -> bool:
        now_iso = _utc_now().isoformat()
        cur = self._conn.execute(
            "UPDATE paired_devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (now_iso, device_id),
        )
        # Invalidate any unconsumed WS tickets owned by the revoked device
        self._conn.execute(
            "UPDATE ws_tickets SET consumed_at = ? WHERE device_id = ? AND consumed_at IS NULL",
            (now_iso, device_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def create_ws_ticket(
        self,
        device_id: str,
        *,
        scope: str = "events",
        resource_id: str | None = None,
    ) -> tuple[str, str]:
        """Mint a single-use short-lived WebSocket authentication ticket."""
        if scope not in {"events", "terminal"}:
            raise AppError("INVALID_SCOPE", "Invalid WebSocket ticket scope.", status_code=400)
        now = _utc_now()
        expires = now + timedelta(seconds=self._ws_ticket_ttl_seconds)
        ticket = f"wst_{secrets.token_urlsafe(24)}"
        self._conn.execute(
            """
            INSERT INTO ws_tickets (ticket_hash, device_id, scope, resource_id, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (hash_secret(ticket), device_id, scope, resource_id, expires.isoformat(), now.isoformat()),
        )
        self._conn.commit()
        return ticket, expires.isoformat()

    def consume_ws_ticket(
        self,
        ticket: str | None,
        *,
        expected_scope: str,
        expected_resource_id: str | None = None,
    ) -> AuthenticatedDevice | None:
        """Atomically consume a single-use WS ticket. Returns device or None if invalid/reused/expired."""
        if not ticket or len(ticket) < 16:
            return None
        now = _utc_now()
        t_hash = hash_secret(ticket)
        row = self._conn.execute(
            """
            SELECT t.device_id, t.scope, t.resource_id, t.expires_at, t.consumed_at,
                   d.device_name, d.client_type, d.revoked_at
            FROM ws_tickets t
            JOIN paired_devices d ON d.id = t.device_id
            WHERE t.ticket_hash = ?
            """,
            (t_hash,),
        ).fetchone()
        if row is None:
            return None
        if row["consumed_at"] is not None or row["revoked_at"] is not None:
            return None
        if row["scope"] != expected_scope:
            return None
        if expected_resource_id is not None and row["resource_id"] != expected_resource_id:
            return None
        if now > datetime.fromisoformat(row["expires_at"]):
            return None

        cur = self._conn.execute(
            "UPDATE ws_tickets SET consumed_at = ? WHERE ticket_hash = ? AND consumed_at IS NULL",
            (now.isoformat(), t_hash),
        )
        self._conn.commit()
        if cur.rowcount != 1:
            return None
        return AuthenticatedDevice(
            id=str(row["device_id"]),
            device_name=str(row["device_name"]),
            client_type=str(row["client_type"]),
        )
