"""Pydantic v2 request/response schemas for API v1."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class PairRequest(BaseModel):
    pairing_code: str = Field(..., min_length=4, max_length=32)
    device_name: str = Field(..., min_length=1, max_length=80)
    client_type: Literal["android", "web", "cli"]


class PairResponse(BaseModel):
    device_id: str
    device_name: str
    client_type: str
    access_token: str


class WsTicketRequest(BaseModel):
    scope: Literal["events", "terminal"] = "events"
    resource_id: str | None = Field(default=None, max_length=64)


class WsTicketResponse(BaseModel):
    ticket: str
    scope: str
    expires_at: str


class ApprovalConfirmRequest(BaseModel):
    confirmation_phrase: str | None = Field(default=None, max_length=120)


class OperationExecuteRequest(BaseModel):
    args: dict[str, Any] = Field(default_factory=dict)
    approval_id: str | None = Field(default=None, max_length=64)


class CommandInspectRequest(BaseModel):
    command_text: str = Field(..., min_length=1, max_length=2000)
