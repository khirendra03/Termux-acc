"""Versioned REST (`/api/v1`) and WebSocket (`/ws/v1`) routers."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, WebSocket, WebSocketDisconnect

from ...core.errors import AppError
from ...security.auth import AuthenticatedDevice, AuthService
from ...security.middleware import is_host_allowed, is_origin_allowed
from ...security.policy import ApprovalService, PolicyTier, inspect_suspicious_command
from ...services.audit import AuditService
from ...services.command_runner import StructuredCommandRunner
from ...services.event_bus import EventBus
from .schemas import (
    ApprovalConfirmRequest,
    CommandInspectRequest,
    OperationExecuteRequest,
    PairRequest,
    PairResponse,
    WsTicketRequest,
    WsTicketResponse,
)

api_router = APIRouter(prefix="/api/v1")
ws_router = APIRouter(prefix="/ws/v1")


def _get_auth(request: Request) -> AuthService:
    return request.app.state.auth


def _get_approvals(request: Request) -> ApprovalService:
    return request.app.state.approvals


def _get_runner(request: Request) -> StructuredCommandRunner:
    return request.app.state.runner


def _get_audit(request: Request) -> AuditService:
    return request.app.state.audit


def _get_events(request: Request) -> EventBus:
    return request.app.state.events


def require_device(
    request: Request,
    authorization: str = Header(default=""),
) -> AuthenticatedDevice:
    auth: AuthService = request.app.state.auth
    return auth.verify_bearer_token(authorization)


@api_router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    """Minimal public liveness endpoint (exposes no secrets or filesystem paths)."""
    uptime_s = round(time.monotonic() - request.app.state.started_at, 2)
    return {
        "status": "ok",
        "version": request.app.state.settings.version,
        "uptime_s": uptime_s,
    }


@api_router.post("/auth/pair", response_model=PairResponse)
async def pair_device(
    body: PairRequest,
    request: Request,
    auth: AuthService = Depends(_get_auth),
    audit: AuditService = Depends(_get_audit),
    events: EventBus = Depends(_get_events),
) -> PairResponse:
    client_host = request.client.host if request.client else "local"
    try:
        device, token = auth.pair_device(
            body.pairing_code,
            body.device_name,
            body.client_type,
            client_key=client_host,
        )
    except AppError as exc:
        audit.log_command(
            request_id=request.state.request_id,
            device_id=None,
            module="auth",
            operation_id="auth.pair",
            policy_tier=PolicyTier.CONTROLLED.value,
            args={"device_name": body.device_name, "client_type": body.client_type},
            status="denied",
            output_excerpt=exc.code,
        )
        raise

    audit.log_command(
        request_id=request.state.request_id,
        device_id=device.id,
        module="auth",
        operation_id="auth.pair",
        policy_tier=PolicyTier.CONTROLLED.value,
        args={"device_name": device.device_name, "client_type": device.client_type},
        status="ok",
    )
    audit.notify(
        level="info",
        module="auth",
        title="Device paired",
        message=f"Paired {device.client_type} client '{device.device_name}'.",
    )
    await events.publish("auth.device_paired", {"device_id": device.id, "device_name": device.device_name})
    return PairResponse(
        device_id=device.id,
        device_name=device.device_name,
        client_type=device.client_type,
        access_token=token,
    )


@api_router.post("/auth/ws-ticket", response_model=WsTicketResponse)
async def create_ws_ticket(
    body: WsTicketRequest,
    device: AuthenticatedDevice = Depends(require_device),
    auth: AuthService = Depends(_get_auth),
) -> WsTicketResponse:
    ticket, expires_at = auth.create_ws_ticket(
        device.id,
        scope=body.scope,
        resource_id=body.resource_id,
    )
    return WsTicketResponse(ticket=ticket, scope=body.scope, expires_at=expires_at)


@api_router.get("/auth/devices")
async def list_devices(
    _device: AuthenticatedDevice = Depends(require_device),
    auth: AuthService = Depends(_get_auth),
) -> dict[str, Any]:
    return {"devices": auth.list_devices()}


@api_router.delete("/auth/devices/{device_id}")
async def revoke_device(
    device_id: str,
    request: Request,
    approval_id: str | None = Header(default=None, alias="X-Approval-Id"),
    device: AuthenticatedDevice = Depends(require_device),
    auth: AuthService = Depends(_get_auth),
    approvals: ApprovalService = Depends(_get_approvals),
    audit: AuditService = Depends(_get_audit),
    events: EventBus = Depends(_get_events),
) -> dict[str, Any]:
    from ...security.policy import OperationSpec

    spec = OperationSpec(
        operation_id="auth.device_revoke",
        module="auth",
        policy_tier=PolicyTier.RESTRICTED,
        description="Revoke a paired device token immediately.",
        impact_summary=f"Revokes access for device '{device_id}' and invalidates its WebSocket tickets.",
        confirmation_phrase="CONFIRM REVOKE DEVICE",
    )
    approvals.create_or_require(
        device_id=device.id,
        spec=spec,
        args={"target_device_id": device_id},
        preview=f"auth.revoke_device {device_id}",
        approval_id=approval_id,
    )
    revoked = auth.revoke_device(device_id)
    if not revoked:
        raise AppError("DEVICE_NOT_FOUND", "Device not found or already revoked.", status_code=404)

    audit.log_command(
        request_id=request.state.request_id,
        device_id=device.id,
        module="auth",
        operation_id="auth.device_revoke",
        policy_tier=PolicyTier.RESTRICTED.value,
        args={"target_device_id": device_id},
        approval_id=approval_id,
        status="ok",
    )
    await events.publish("auth.device_revoked", {"device_id": device_id})
    return {"revoked": True, "device_id": device_id}


@api_router.get("/approvals/pending")
async def list_pending_approvals(
    device: AuthenticatedDevice = Depends(require_device),
    approvals: ApprovalService = Depends(_get_approvals),
) -> dict[str, Any]:
    return {"approvals": approvals.list_pending(device.id)}


@api_router.post("/approvals/{approval_id}/confirm")
async def confirm_approval(
    approval_id: str,
    body: ApprovalConfirmRequest,
    device: AuthenticatedDevice = Depends(require_device),
    approvals: ApprovalService = Depends(_get_approvals),
    events: EventBus = Depends(_get_events),
) -> dict[str, Any]:
    result = approvals.confirm(
        approval_id=approval_id,
        device_id=device.id,
        confirmation_phrase=body.confirmation_phrase,
    )
    await events.publish("approval.confirmed", result)
    return result


@api_router.get("/operations")
async def list_operations(
    _device: AuthenticatedDevice = Depends(require_device),
    runner: StructuredCommandRunner = Depends(_get_runner),
) -> dict[str, Any]:
    return {"operations": runner.list_operations()}


@api_router.post("/operations/{operation_id}/execute")
async def execute_operation(
    operation_id: str,
    body: OperationExecuteRequest,
    request: Request,
    header_approval_id: str | None = Header(default=None, alias="X-Approval-Id"),
    device: AuthenticatedDevice = Depends(require_device),
    runner: StructuredCommandRunner = Depends(_get_runner),
) -> dict[str, Any]:
    approval_id = header_approval_id or body.approval_id
    res = await runner.execute(
        operation_id=operation_id,
        args=body.args,
        device_id=device.id,
        request_id=request.state.request_id,
        approval_id=approval_id,
    )
    return {
        "operation_id": res.operation_id,
        "policy_tier": res.policy_tier,
        "exit_code": res.exit_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "truncated": res.truncated,
        "duration_ms": res.duration_ms,
        "data": res.data,
    }


@api_router.post("/security/inspect-command")
async def inspect_command(
    body: CommandInspectRequest,
    _device: AuthenticatedDevice = Depends(require_device),
) -> dict[str, Any]:
    """Read-only suspicious command inspector for AI proposals and templates (never executes)."""
    findings = inspect_suspicious_command(body.command_text)
    return {
        "warnings": findings,
        "has_warnings": len(findings) > 0,
        "execution_state": "not_executed",
    }


@api_router.get("/dashboard/summary")
async def dashboard_summary(
    request: Request,
    device: AuthenticatedDevice = Depends(require_device),
    runner: StructuredCommandRunner = Depends(_get_runner),
    audit: AuditService = Depends(_get_audit),
    approvals: ApprovalService = Depends(_get_approvals),
) -> dict[str, Any]:
    summary_res = await runner.execute(
        operation_id="device.summary",
        args={},
        device_id=device.id,
        request_id=request.state.request_id,
    )
    conn = request.app.state.db
    unread_count = int(
        conn.execute("SELECT COUNT(*) FROM notifications WHERE read_at IS NULL").fetchone()[0]
    )
    active_sessions = int(
        conn.execute("SELECT COUNT(*) FROM terminal_sessions WHERE status = 'active'").fetchone()[0]
    )
    project_count = int(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0])

    return {
        "status": "online",
        "version": request.app.state.settings.version,
        "device": summary_res.data,
        "counts": {
            "unread_notifications": unread_count,
            "active_terminal_sessions": active_sessions,
            "projects": project_count,
            "pending_approvals": len(approvals.list_pending(device.id)),
        },
        "recent_activity": audit.recent_activity(limit=10),
    }


@ws_router.websocket("/events")
async def ws_events(
    websocket: WebSocket,
    ticket: str | None = Query(default=None),
) -> None:
    """Authenticated live event stream requiring a single-use WS ticket + Host/Origin check."""
    settings = websocket.app.state.settings
    if not is_host_allowed(websocket.headers.get("host"), settings):
        await websocket.close(code=4400)
        return
    if not is_origin_allowed(websocket.headers.get("origin"), settings):
        await websocket.close(code=4403)
        return

    auth: AuthService = websocket.app.state.auth
    device = auth.consume_ws_ticket(ticket, expected_scope="events")
    if device is None:
        await websocket.close(code=4401)
        return

    await websocket.accept()
    events: EventBus = websocket.app.state.events
    await websocket.send_json(
        {"type": "connection.ready", "payload": {"device_id": device.id, "scope": "events"}}
    )

    try:
        async with events.subscribe() as queue:
            while True:
                event_task = asyncio.create_task(queue.get())
                recv_task = asyncio.create_task(websocket.receive_text())
                done, pending = await asyncio.wait(
                    {event_task, recv_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for p in pending:
                    p.cancel()
                    try:
                        await p
                    except (asyncio.CancelledError, Exception):
                        pass

                if recv_task in done:
                    msg = recv_task.result()
                    if msg.strip().lower() == "ping":
                        await websocket.send_json({"type": "pong", "payload": {}})
                if event_task in done:
                    await websocket.send_json(event_task.result())
    except WebSocketDisconnect:
        return
