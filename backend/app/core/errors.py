"""Standard error envelope and exception types matching docs/API.md."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Structured domain/security exception serialized to the standard envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        *,
        policy_tier: str | None = None,
        approval_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.policy_tier = policy_tier
        self.approval_id = approval_id
        self.details = details or {}

    def to_payload(self, request_id: str) -> dict[str, Any]:
        error_obj: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "request_id": request_id,
            "details": self.details,
        }
        if self.policy_tier is not None:
            error_obj["policy_tier"] = self.policy_tier
        if self.approval_id is not None:
            error_obj["approval_id"] = self.approval_id
        return {"error": error_obj}
