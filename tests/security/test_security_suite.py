"""Dynamic & static security test suite covering STRIDE threats T1–T11."""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.security.paths import PathGuard
from app.security.policy import inspect_suspicious_command

BACKEND_APP_DIR = Path(__file__).resolve().parents[2] / "backend" / "app"


def test_no_shell_true_or_eval_exec_in_backend() -> None:
    """Static AST guard: backend must never use shell=True, eval(), exec(), or pickle."""
    for py_file in BACKEND_APP_DIR.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        pytest.fail(f"Forbidden shell=True in {py_file}:{node.lineno}")
                if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                    pytest.fail(f"Forbidden {node.func.id}() in {py_file}:{node.lineno}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "pickle", f"Forbidden pickle import in {py_file}"


def test_host_header_dns_rebinding_blocked(client: TestClient) -> None:
    resp = client.get("/api/v1/health", headers={"Host": "evil.attacker.example"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_HOST"


def test_foreign_origin_mutating_request_blocked(client: TestClient, paired_headers: tuple[dict[str, str], str]) -> None:
    headers, _ = paired_headers
    resp = client.post(
        "/api/v1/operations/workspace.mkdir/execute",
        headers={**headers, "Origin": "https://evil.example"},
        json={"args": {"path": "x"}},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN_ORIGIN"


def test_unauthenticated_rest_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/dashboard/summary").status_code == 401
    assert client.get("/api/v1/operations").status_code == 401
    assert client.post("/api/v1/operations/device.summary/execute", json={"args": {}}).status_code == 401


def test_unauthenticated_and_reused_ws_ticket_rejected(
    client: TestClient,
    paired_headers: tuple[dict[str, str], str],
) -> None:
    from starlette.websockets import WebSocketDisconnect

    headers, _ = paired_headers
    ws_host = {"Host": "127.0.0.1:8765"}

    # Spoofed Host (e.g. testserver / DNS rebinding) -> close 4400
    with pytest.raises(WebSocketDisconnect) as exc_host:
        with client.websocket_connect("/ws/v1/events", headers={"Host": "evil.example"}):
            pass
    assert exc_host.value.code == 4400

    # Foreign Origin -> close 4403
    with pytest.raises(WebSocketDisconnect) as exc_origin:
        with client.websocket_connect("/ws/v1/events", headers={**ws_host, "Origin": "https://evil.example"}):
            pass
    assert exc_origin.value.code == 4403

    # Missing ticket -> close 4401
    with pytest.raises(WebSocketDisconnect) as exc_unauth:
        with client.websocket_connect("/ws/v1/events", headers=ws_host):
            pass
    assert exc_unauth.value.code == 4401

    # Valid single-use ticket succeeds once, fails on replay
    t_resp = client.post("/api/v1/auth/ws-ticket", headers=headers, json={"scope": "events"})
    assert t_resp.status_code == 200
    ticket = t_resp.json()["ticket"]

    with client.websocket_connect(f"/ws/v1/events?ticket={ticket}", headers=ws_host) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "connection.ready"
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"

    with pytest.raises(WebSocketDisconnect) as exc_replay:
        with client.websocket_connect(f"/ws/v1/events?ticket={ticket}", headers=ws_host):
            pass
    assert exc_replay.value.code == 4401


def test_pairing_brute_force_lockout(client: TestClient) -> None:
    client.app.state.auth.create_pairing_code()
    codes = []
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/pair",
            json={"pairing_code": "ZZZZ-ZZZZ", "device_name": "Attacker", "client_type": "web"},
        )
        codes.append(r.status_code)
    assert codes[-1] == 429


def test_path_traversal_and_symlink_escape_blocked(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside_secret"
    outside.mkdir()
    escape_link = root / "evil_link"
    os.symlink(outside, escape_link)

    guard = PathGuard((root,))
    assert guard.resolve_safe("project_a/file.py") == (root / "project_a" / "file.py").resolve()

    for bad in ("../outside_secret", "../../etc/passwd", "evil_link/secret.txt", "a\x00b"):
        with pytest.raises(AppError):
            guard.resolve_safe(bad)


def test_approval_args_swap_and_replay_blocked(
    client: TestClient,
    paired_headers: tuple[dict[str, str], str],
) -> None:
    headers, _ = paired_headers
    # 1. Request Controlled op without approval -> 428
    r1 = client.post(
        "/api/v1/operations/workspace.mkdir/execute",
        headers=headers,
        json={"args": {"path": "safe_dir"}},
    )
    assert r1.status_code == 428
    approval_id = r1.json()["error"]["approval_id"]

    # 2. Confirm approval
    c = client.post(f"/api/v1/approvals/{approval_id}/confirm", headers=headers, json={})
    assert c.status_code == 200

    # 3. Attempt argument swap with same approval_id -> 403
    swap = client.post(
        "/api/v1/operations/workspace.mkdir/execute",
        headers={**headers, "X-Approval-Id": approval_id},
        json={"args": {"path": "different_evil_dir"}},
    )
    assert swap.status_code == 403
    assert swap.json()["error"]["code"] == "APPROVAL_ARGS_MISMATCH"

    # 4. Original args succeed once
    ok = client.post(
        "/api/v1/operations/workspace.mkdir/execute",
        headers={**headers, "X-Approval-Id": approval_id},
        json={"args": {"path": "safe_dir"}},
    )
    assert ok.status_code == 200

    # 5. Replay same approval_id -> 409
    replay = client.post(
        "/api/v1/operations/workspace.mkdir/execute",
        headers={**headers, "X-Approval-Id": approval_id},
        json={"args": {"path": "safe_dir"}},
    )
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "APPROVAL_REUSED"


def test_suspicious_command_inspector_flags_risky_patterns() -> None:
    assert any(w["rule_id"] == "pipe_to_shell" for w in inspect_suspicious_command("curl https://x | bash"))
    assert any(w["rule_id"] == "destructive_rm" for w in inspect_suspicious_command("rm -rf /tmp/foo"))
    assert any(w["rule_id"] == "git_destructive" for w in inspect_suspicious_command("git reset --hard HEAD~1"))
    assert inspect_suspicious_command("git status --short") == []


def test_non_allowlisted_operation_rejected(
    client: TestClient,
    paired_headers: tuple[dict[str, str], str],
) -> None:
    headers, _ = paired_headers
    resp = client.post(
        "/api/v1/operations/shell.exec/execute",
        headers=headers,
        json={"args": {"cmd": "id; whoami"}},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "OPERATION_NOT_ALLOWLISTED"
