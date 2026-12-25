"""Centralized secret redaction for logs, audit records, exports, and AI egress."""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_fine_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_like_key", re.compile(r"\bsk-[A-Za-z0-9\-_]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("bearer_header", re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9\-._~+/]+=*")),
    ("basic_header", re.compile(r"(?i)(Basic\s+)[A-Za-z0-9+/]+=*")),
    (
        "kv_secret",
        re.compile(
            r"(?i)(\b(?:api[_-]?key|secret|token|password|passwd|client_secret|access_token|refresh_token|authorization|gemini_api_key|github_token)\b\s*[:=]\s*[\"']?)([^\s\"',;&}]{4,})"
        ),
    ),
    ("termux_cc_token", re.compile(r"\btcc_[A-Za-z0-9_\-]{20,}\b")),
)

_SENSITIVE_KEY_NAMES = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "bearer",
        "client_secret",
        "credential",
        "credentials",
        "gemini_api_key",
        "github_token",
        "pairing_code",
        "password",
        "passwd",
        "private_key",
        "refresh_token",
        "secret",
        "token",
        "access_token",
        "x-api-key",
        "cookie",
        "set-cookie",
    }
)


def redact_text(text: str) -> tuple[str, int]:
    """Scrub known secret patterns from text. Returns (redacted_text, replacement_count)."""
    if not text:
        return text, 0
    total = 0
    result = text
    for name, pattern in _PATTERNS:
        if name in {"bearer_header", "basic_header", "kv_secret"}:
            result, count = pattern.subn(rf"\1{REDACTED}", result)
        else:
            result, count = pattern.subn(REDACTED, result)
        total += count
    return result, total


def redact_data(obj: Any) -> tuple[Any, int]:
    """Recursively redact secrets from dicts, lists, and strings."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        total = 0
        for key, value in obj.items():
            key_norm = str(key).strip().lower()
            if key_norm in _SENSITIVE_KEY_NAMES and value not in (None, "", []):
                out[key] = REDACTED
                total += 1
            else:
                redacted_val, cnt = redact_data(value)
                out[key] = redacted_val
                total += cnt
        return out, total
    if isinstance(obj, list):
        out_list: list[Any] = []
        total = 0
        for item in obj:
            redacted_item, cnt = redact_data(item)
            out_list.append(redacted_item)
            total += cnt
        return out_list, total
    if isinstance(obj, tuple):
        items, cnt = redact_data(list(obj))
        return tuple(items), cnt
    return obj, 0
