"""Security middleware: Host allowlist, Origin checks, body size cap, and headers."""

from __future__ import annotations

import uuid
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from ..core.config import Settings

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def is_host_allowed(host_header: str | None, settings: Settings) -> bool:
    if not host_header:
        return False
    return host_header.strip().lower() in settings.allowed_host_headers


def is_origin_allowed(origin_header: str | None, settings: Settings) -> bool:
    # Native clients (Android OkHttp, CLI) omit Origin; browser cross-origin calls include it.
    if not origin_header:
        return True
    normalized = origin_header.strip().rstrip("/").lower()
    return normalized in settings.allowed_origin_set


class SecurityGuardMiddleware(BaseHTTPMiddleware):
    """Enforces DNS-rebinding protection, Origin checks, request size cap, and security headers."""

    def __init__(self, app: Callable, settings: Settings) -> None:
        super().__init__(app)
        self._settings = settings

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        request_id = f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = request_id

        # 1. Host header allowlist (blocks DNS rebinding)
        host = request.headers.get("host")
        if not is_host_allowed(host, self._settings):
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "INVALID_HOST",
                        "message": "Request Host header is not allowlisted.",
                        "request_id": request_id,
                        "details": {},
                    }
                },
            )

        # 2. Origin allowlist on mutating requests (blocks drive-by cross-origin requests)
        if request.method in _MUTATING_METHODS:
            origin = request.headers.get("origin")
            if not is_origin_allowed(origin, self._settings):
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "FORBIDDEN_ORIGIN",
                            "message": "Cross-origin mutating requests are blocked.",
                            "request_id": request_id,
                            "details": {},
                        }
                    },
                )

        # 3. Content-Length body size cap
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self._settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "PAYLOAD_TOO_LARGE",
                                "message": f"Request exceeds maximum size of {self._settings.max_request_body_bytes} bytes.",
                                "request_id": request_id,
                                "details": {},
                            }
                        },
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": {
                            "code": "INVALID_CONTENT_LENGTH",
                            "message": "Malformed Content-Length header.",
                            "request_id": request_id,
                            "details": {},
                        }
                    },
                )

        response = await call_next(request)

        # 4. Security headers
        response.headers["X-Request-Id"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else response.headers.get("Cache-Control", "no-cache")
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "connect-src 'self' ws://127.0.0.1:* ws://localhost:*; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; "
            "img-src 'self' data:; "
            "frame-ancestors 'none'"
        )
        return response
