"""Layered configuration loader for Termux AI Command Center.

Precedence (lowest to highest):
1. Committed defaults: config/app.default.toml
2. User overrides: ~/.config/termux-cc/config.toml
3. Environment variables: TERMUX_CC_*
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "app.default.toml"
USER_CONFIG_PATH = Path.home() / ".config" / "termux-cc" / "config.toml"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _expand_path(raw: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(raw))).resolve()


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    workers: int = 1
    max_request_body_bytes: int = 2_097_152
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost")
    allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:8765",
        "http://localhost:8765",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )

    data_dir: Path = field(default_factory=lambda: _expand_path("~/.local/share/termux-cc"))
    db_filename: str = "command_center.db"
    backup_dir: Path = field(default_factory=lambda: _expand_path("~/.local/share/termux-cc/backups"))
    max_backups: int = 5
    workspace_roots: tuple[Path, ...] = field(default_factory=lambda: (_expand_path("~/projects"),))
    file_preview_max_bytes: int = 262_144

    pairing_code_length: int = 8
    pairing_code_ttl_seconds: int = 120
    pairing_max_attempts: int = 5
    pairing_lockout_seconds: int = 300
    ws_ticket_ttl_seconds: int = 30
    approval_ttl_seconds: int = 120
    require_phrase_for_restricted: bool = True
    rate_limit_pair_per_minute: int = 5

    default_timeout_seconds: int = 60
    max_output_bytes: int = 524_288
    max_concurrent_pty_sessions: int = 4
    pty_buffer_max_bytes: int = 262_144
    pty_idle_timeout_seconds: int = 1800

    audit_logs_max_days: int = 90
    audit_logs_max_rows: int = 20_000
    notifications_max_days: int = 30
    notifications_max_rows: int = 5_000
    metric_samples_max_hours: int = 24

    ai_provider: str = "gemini"
    ai_offline_fallback: bool = True
    ai_redact_before_egress: bool = True
    ai_timeout_seconds: int = 30

    version: str = "0.2.0-m1"

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_filename

    @property
    def allowed_host_headers(self) -> frozenset[str]:
        headers: set[str] = set()
        for h in self.allowed_hosts:
            headers.add(h.lower())
            headers.add(f"{h.lower()}:{self.port}")
        return frozenset(headers)

    @property
    def allowed_origin_set(self) -> frozenset[str]:
        return frozenset(o.rstrip("/").lower() for o in self.allowed_origins)


def load_settings(
    default_path: Path | None = None,
    user_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> Settings:
    """Load settings from default TOML, optional user TOML, and env vars."""
    environ = os.environ if env is None else env
    raw: dict[str, Any] = {}

    d_path = default_path if default_path is not None else DEFAULT_CONFIG_PATH
    if d_path.is_file():
        with d_path.open("rb") as fh:
            raw = _deep_merge(raw, tomllib.load(fh))

    u_path = user_path if user_path is not None else USER_CONFIG_PATH
    if u_path.is_file():
        with u_path.open("rb") as fh:
            raw = _deep_merge(raw, tomllib.load(fh))

    server = raw.get("server", {})
    storage = raw.get("storage", {})
    security = raw.get("security", {})
    execution = raw.get("execution", {})
    retention = raw.get("retention", {})
    ai = raw.get("ai", {})

    host = environ.get("TERMUX_CC_HOST", server.get("host", "127.0.0.1")).strip()
    port = int(environ.get("TERMUX_CC_PORT", server.get("port", 8765)))

    data_dir = _expand_path(
        environ.get("TERMUX_CC_DATA_DIR", storage.get("data_dir", "~/.local/share/termux-cc"))
    )
    backup_dir_raw = environ.get("TERMUX_CC_BACKUP_DIR")
    if backup_dir_raw:
        backup_dir = _expand_path(backup_dir_raw)
    elif "backup_dir" in storage and "TERMUX_CC_DATA_DIR" not in environ:
        backup_dir = _expand_path(storage["backup_dir"])
    else:
        backup_dir = data_dir / "backups"

    ws_env = environ.get("TERMUX_CC_WORKSPACE_ROOT")
    if ws_env:
        workspace_roots = tuple(_expand_path(p.strip()) for p in ws_env.split(os.pathsep) if p.strip())
    else:
        roots = storage.get("workspace_roots", ["~/projects"])
        workspace_roots = tuple(_expand_path(r) for r in roots)

    allowed_hosts = tuple(server.get("allowed_hosts", ["127.0.0.1", "localhost"]))
    configured_origins = list(server.get("allowed_origins", []))
    # Ensure configured host:port is always allowlisted when overridden via env
    for h in allowed_hosts:
        candidate = f"http://{h}:{port}"
        if candidate not in configured_origins:
            configured_origins.append(candidate)

    return Settings(
        host=host,
        port=port,
        workers=int(server.get("workers", 1)),
        max_request_body_bytes=int(server.get("max_request_body_bytes", 2_097_152)),
        allowed_hosts=allowed_hosts,
        allowed_origins=tuple(configured_origins),
        data_dir=data_dir,
        db_filename=str(storage.get("db_filename", "command_center.db")),
        backup_dir=backup_dir,
        max_backups=int(storage.get("max_backups", 5)),
        workspace_roots=workspace_roots,
        file_preview_max_bytes=int(storage.get("file_preview_max_bytes", 262_144)),
        pairing_code_length=int(security.get("pairing_code_length", 8)),
        pairing_code_ttl_seconds=int(security.get("pairing_code_ttl_seconds", 120)),
        pairing_max_attempts=int(security.get("pairing_max_attempts", 5)),
        pairing_lockout_seconds=int(security.get("pairing_lockout_seconds", 300)),
        ws_ticket_ttl_seconds=int(security.get("ws_ticket_ttl_seconds", 30)),
        approval_ttl_seconds=int(security.get("approval_ttl_seconds", 120)),
        require_phrase_for_restricted=bool(security.get("require_phrase_for_restricted", True)),
        rate_limit_pair_per_minute=int(security.get("rate_limit_pair_per_minute", 5)),
        default_timeout_seconds=int(execution.get("default_timeout_seconds", 60)),
        max_output_bytes=int(execution.get("max_output_bytes", 524_288)),
        max_concurrent_pty_sessions=int(execution.get("max_concurrent_pty_sessions", 4)),
        pty_buffer_max_bytes=int(execution.get("pty_buffer_max_bytes", 262_144)),
        pty_idle_timeout_seconds=int(execution.get("pty_idle_timeout_seconds", 1800)),
        audit_logs_max_days=int(retention.get("audit_logs_max_days", 90)),
        audit_logs_max_rows=int(retention.get("audit_logs_max_rows", 20_000)),
        notifications_max_days=int(retention.get("notifications_max_days", 30)),
        notifications_max_rows=int(retention.get("notifications_max_rows", 5_000)),
        metric_samples_max_hours=int(retention.get("metric_samples_max_hours", 24)),
        ai_provider=environ.get("AI_PROVIDER", ai.get("provider", "gemini")).strip(),
        ai_offline_fallback=bool(ai.get("offline_fallback", True)),
        ai_redact_before_egress=bool(ai.get("redact_before_egress", True)),
        ai_timeout_seconds=int(ai.get("timeout_seconds", 30)),
    )
