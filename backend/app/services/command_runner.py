"""Allowlisted structured command runner (STRICTLY shell=False, bounded output & timeouts)."""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from ..core.config import Settings
from ..core.errors import AppError
from ..security.paths import PathGuard
from ..security.policy import ApprovalService, OperationSpec, PolicyTier
from ..security.redactor import redact_text
from .audit import AuditService
from .event_bus import EventBus


@dataclass(frozen=True)
class CommandResult:
    operation_id: str
    policy_tier: str
    exit_code: int
    stdout: str
    stderr: str
    truncated: bool
    duration_ms: int
    data: dict[str, Any] | None = None


async def run_exec_bounded(
    argv: list[str],
    *,
    cwd: str | None = None,
    timeout_seconds: int = 60,
    max_output_bytes: int = 524_288,
    env: dict[str, str] | None = None,
) -> tuple[int, str, str, bool, int]:
    """Run an executable via argument array (shell=False) with timeout and bounded buffers."""
    if not argv or not isinstance(argv[0], str) or not argv[0]:
        raise AppError("INVALID_COMMAND", "Command argument array must be non-empty.", status_code=400)

    start = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )

    stdout_buf = bytearray()
    stderr_buf = bytearray()
    truncated = False

    async def _drain(stream: asyncio.StreamReader | None, target: bytearray) -> None:
        nonlocal truncated
        if stream is None:
            return
        while True:
            chunk = await stream.read(4096)
            if not chunk:
                break
            remaining = max_output_bytes - len(target)
            if remaining > 0:
                target.extend(chunk[:remaining])
            if len(chunk) > max(0, remaining):
                truncated = True

    try:
        await asyncio.wait_for(
            asyncio.gather(_drain(proc.stdout, stdout_buf), _drain(proc.stderr, stderr_buf), proc.wait()),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
        elapsed = int((time.monotonic() - start) * 1000)
        raise AppError(
            "COMMAND_TIMEOUT",
            f"Operation timed out after {timeout_seconds}s.",
            status_code=504,
            details={"duration_ms": elapsed},
        )

    elapsed = int((time.monotonic() - start) * 1000)
    out_text, _ = redact_text(stdout_buf.decode("utf-8", errors="replace"))
    err_text, _ = redact_text(stderr_buf.decode("utf-8", errors="replace"))
    return int(proc.returncode or 0), out_text, err_text, truncated, elapsed


def _read_memory_info() -> dict[str, int]:
    """Read Linux/Android /proc/meminfo without spawning shell commands."""
    info: dict[str, int] = {}
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split(":")
                if len(parts) == 2:
                    key = parts[0].strip()
                    val = parts[1].strip().split()[0]
                    if val.isdigit():
                        info[key] = int(val) * 1024
    except OSError:
        pass
    return info


def _read_self_rss_bytes() -> int:
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


HandlerFn = Callable[[dict[str, Any]], Awaitable[CommandResult]]


@dataclass(frozen=True)
class RegisteredOperation:
    spec: OperationSpec
    preview_fn: Callable[[dict[str, Any]], str]
    handler: HandlerFn


class StructuredCommandRunner:
    """Registry and policy-enforced executor for allowlisted structured operations."""

    def __init__(
        self,
        settings: Settings,
        approvals: ApprovalService,
        audit: AuditService,
        path_guard: PathGuard,
        events: EventBus,
    ) -> None:
        self._settings = settings
        self._approvals = approvals
        self._audit = audit
        self._path_guard = path_guard
        self._events = events
        self._ops: dict[str, RegisteredOperation] = {}
        self._register_core_operations()

    def _register(
        self,
        spec: OperationSpec,
        preview_fn: Callable[[dict[str, Any]], str],
        handler: HandlerFn,
    ) -> None:
        self._ops[spec.operation_id] = RegisteredOperation(spec=spec, preview_fn=preview_fn, handler=handler)

    def list_operations(self) -> list[dict[str, Any]]:
        return [
            {
                "operation_id": op.spec.operation_id,
                "module": op.spec.module,
                "policy_tier": op.spec.policy_tier.value,
                "description": op.spec.description,
                "impact_summary": op.spec.impact_summary,
                "requires_confirmation_phrase": op.spec.policy_tier == PolicyTier.RESTRICTED,
            }
            for op in sorted(self._ops.values(), key=lambda o: o.spec.operation_id)
        ]

    def get_spec(self, operation_id: str) -> OperationSpec | None:
        op = self._ops.get(operation_id)
        return op.spec if op else None

    async def execute(
        self,
        *,
        operation_id: str,
        args: dict[str, Any],
        device_id: str,
        request_id: str,
        approval_id: str | None = None,
    ) -> CommandResult:
        op = self._ops.get(operation_id)
        if op is None:
            self._audit.log_command(
                request_id=request_id,
                device_id=device_id,
                module="core",
                operation_id=operation_id,
                policy_tier=PolicyTier.READ_ONLY.value,
                args=args,
                status="denied",
            )
            raise AppError(
                "OPERATION_NOT_ALLOWLISTED",
                f"Operation '{operation_id}' is not registered in the allowlist.",
                status_code=403,
            )

        preview = op.preview_fn(args)

        try:
            self._approvals.create_or_require(
                device_id=device_id,
                spec=op.spec,
                args=args,
                preview=preview,
                approval_id=approval_id,
            )
        except AppError as exc:
            self._audit.log_command(
                request_id=request_id,
                device_id=device_id,
                module=op.spec.module,
                operation_id=operation_id,
                policy_tier=op.spec.policy_tier.value,
                args=args,
                approval_id=exc.approval_id or approval_id,
                status="approval_required" if exc.status_code == 428 else "denied",
            )
            raise

        try:
            result = await op.handler(args)
        except AppError as exc:
            self._audit.log_command(
                request_id=request_id,
                device_id=device_id,
                module=op.spec.module,
                operation_id=operation_id,
                policy_tier=op.spec.policy_tier.value,
                args=args,
                approval_id=approval_id,
                status="timeout" if exc.status_code == 504 else "error",
                output_excerpt=exc.message,
            )
            raise

        self._audit.log_command(
            request_id=request_id,
            device_id=device_id,
            module=op.spec.module,
            operation_id=operation_id,
            policy_tier=op.spec.policy_tier.value,
            args=args,
            approval_id=approval_id,
            exit_code=result.exit_code,
            duration_ms=result.duration_ms,
            status="ok" if result.exit_code == 0 else "error",
            output_excerpt=(result.stdout or result.stderr)[:2048],
        )
        await self._events.publish(
            "operation.completed",
            {
                "operation_id": operation_id,
                "policy_tier": op.spec.policy_tier.value,
                "exit_code": result.exit_code,
                "duration_ms": result.duration_ms,
            },
        )
        return result

    def _register_core_operations(self) -> None:
        # 1. Read-only: device summary (reads /proc + disk directly; zero shell invocation)
        async def _device_summary(_args: dict[str, Any]) -> CommandResult:
            t0 = time.monotonic()
            mem = _read_memory_info()
            root_for_disk = self._path_guard.allowed_roots[0] if self._path_guard.allowed_roots else os.path.expanduser("~")
            disk_target = str(root_for_disk) if os.path.exists(str(root_for_disk)) else "/"
            usage = shutil.disk_usage(disk_target)
            payload = {
                "platform": platform.platform(),
                "machine": platform.machine(),
                "python_version": platform.python_version(),
                "backend_rss_bytes": _read_self_rss_bytes(),
                "ram_total_bytes": mem.get("MemTotal", 0),
                "ram_available_bytes": mem.get("MemAvailable", 0),
                "disk_total_bytes": usage.total,
                "disk_free_bytes": usage.free,
                "termux_api_available": shutil.which("termux-battery-status") is not None,
                "is_termux": os.path.isdir("/data/data/com.termux"),
            }
            return CommandResult(
                operation_id="device.summary",
                policy_tier=PolicyTier.READ_ONLY.value,
                exit_code=0,
                stdout="",
                stderr="",
                truncated=False,
                duration_ms=int((time.monotonic() - t0) * 1000),
                data=payload,
            )

        self._register(
            OperationSpec(
                operation_id="device.summary",
                module="device",
                policy_tier=PolicyTier.READ_ONLY,
                description="Inspect CPU architecture, RAM, disk, Python runtime, and Termux status.",
                impact_summary="Read-only system diagnostics; makes no modifications.",
            ),
            lambda _a: "device.summary (read /proc/meminfo, disk_usage)",
            _device_summary,
        )

        # 2. Read-only: workspace directory listing (path-jailed, no shell)
        async def _workspace_list(args: dict[str, Any]) -> CommandResult:
            t0 = time.monotonic()
            rel = str(args.get("path", "."))
            target = self._path_guard.resolve_safe(rel)
            if not target.exists():
                raise AppError("NOT_FOUND", "Workspace directory does not exist.", status_code=404)
            if not target.is_dir():
                raise AppError("NOT_A_DIRECTORY", "Target path is not a directory.", status_code=400)
            entries = []
            for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:200]:
                entries.append(
                    {
                        "name": entry.name,
                        "is_dir": entry.is_dir(),
                        "is_symlink": entry.is_symlink(),
                    }
                )
            return CommandResult(
                operation_id="workspace.list",
                policy_tier=PolicyTier.READ_ONLY.value,
                exit_code=0,
                stdout="",
                stderr="",
                truncated=False,
                duration_ms=int((time.monotonic() - t0) * 1000),
                data={"path": str(target), "entries": entries},
            )

        self._register(
            OperationSpec(
                operation_id="workspace.list",
                module="projects",
                policy_tier=PolicyTier.READ_ONLY,
                description="List entries inside an allowed workspace directory.",
                impact_summary="Read-only listing bounded to configured workspace roots.",
            ),
            lambda a: f"workspace.list path={a.get('path', '.')}",
            _workspace_list,
        )

        # 3. Controlled: ensure directory inside workspace (validates 428 approval flow end-to-end)
        async def _workspace_mkdir(args: dict[str, Any]) -> CommandResult:
            t0 = time.monotonic()
            rel = str(args.get("path", "")).strip()
            if not rel:
                raise AppError("INVALID_ARGS", "path is required.", status_code=400)
            target = self._path_guard.resolve_safe(rel)
            target.mkdir(parents=True, exist_ok=True)
            return CommandResult(
                operation_id="workspace.mkdir",
                policy_tier=PolicyTier.CONTROLLED.value,
                exit_code=0,
                stdout=f"Created directory: {target}",
                stderr="",
                truncated=False,
                duration_ms=int((time.monotonic() - t0) * 1000),
                data={"path": str(target)},
            )

        self._register(
            OperationSpec(
                operation_id="workspace.mkdir",
                module="projects",
                policy_tier=PolicyTier.CONTROLLED,
                description="Create a folder inside an allowed workspace root.",
                impact_summary="Creates a directory inside the configured workspace root.",
            ),
            lambda a: f"mkdir -p <workspace>/{a.get('path', '')}",
            _workspace_mkdir,
        )

        # 4. Restricted: remove empty directory inside workspace (validates phrase + approval binding)
        async def _workspace_rmdir(args: dict[str, Any]) -> CommandResult:
            t0 = time.monotonic()
            rel = str(args.get("path", "")).strip()
            if not rel:
                raise AppError("INVALID_ARGS", "path is required.", status_code=400)
            target = self._path_guard.resolve_safe(rel)
            if target in self._path_guard.allowed_roots:
                raise AppError("FORBIDDEN_TARGET", "Cannot remove a workspace root directory.", status_code=403)
            if not target.exists():
                raise AppError("NOT_FOUND", "Directory does not exist.", status_code=404)
            if not target.is_dir():
                raise AppError("NOT_A_DIRECTORY", "Target is not a directory.", status_code=400)
            try:
                target.rmdir()
            except OSError as exc:
                raise AppError("DIRECTORY_NOT_EMPTY", f"Directory cannot be removed: {exc}", status_code=409)
            return CommandResult(
                operation_id="workspace.rmdir",
                policy_tier=PolicyTier.RESTRICTED.value,
                exit_code=0,
                stdout=f"Removed empty directory: {target}",
                stderr="",
                truncated=False,
                duration_ms=int((time.monotonic() - t0) * 1000),
                data={"removed_path": str(target)},
            )

        self._register(
            OperationSpec(
                operation_id="workspace.rmdir",
                module="projects",
                policy_tier=PolicyTier.RESTRICTED,
                description="Remove an empty directory inside an allowed workspace root.",
                impact_summary="Permanently removes an empty workspace directory.",
                confirmation_phrase="CONFIRM REMOVE DIR",
            ),
            lambda a: f"rmdir <workspace>/{a.get('path', '')}",
            _workspace_rmdir,
        )
