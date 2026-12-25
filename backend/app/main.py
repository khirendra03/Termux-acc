"""FastAPI application factory for Termux AI Command Center."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .api.v1.routes import api_router, ws_router
from .core.config import Settings, load_settings
from .core.errors import AppError
from .database.connection import connect_sqlite
from .database.migrator import run_migrations
from .database.recovery import reconcile_after_restart
from .security.auth import AuthService
from .security.middleware import SecurityGuardMiddleware
from .security.paths import PathGuard
from .security.policy import ApprovalService
from .services.audit import AuditService
from .services.command_runner import StructuredCommandRunner
from .services.event_bus import EventBus


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings if settings is not None else load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.started_at = time.monotonic()
        app.state.settings = cfg

        # Ensure primary workspace root exists with safe permissions
        for root in cfg.workspace_roots:
            root.mkdir(parents=True, exist_ok=True)

        conn = connect_sqlite(cfg.db_path)
        app.state.db = conn
        app.state.migrations_applied = run_migrations(
            conn,
            cfg.db_path,
            cfg.backup_dir,
            max_backups=cfg.max_backups,
        )
        app.state.recovery_report = reconcile_after_restart(conn)

        app.state.events = EventBus()
        app.state.audit = AuditService(conn)
        app.state.path_guard = PathGuard(cfg.workspace_roots)
        app.state.auth = AuthService(
            conn,
            pairing_code_length=cfg.pairing_code_length,
            pairing_code_ttl_seconds=cfg.pairing_code_ttl_seconds,
            pairing_max_attempts=cfg.pairing_max_attempts,
            ws_ticket_ttl_seconds=cfg.ws_ticket_ttl_seconds,
            rate_limit_pair_per_minute=cfg.rate_limit_pair_per_minute,
        )
        app.state.approvals = ApprovalService(
            conn,
            approval_ttl_seconds=cfg.approval_ttl_seconds,
            require_phrase_for_restricted=cfg.require_phrase_for_restricted,
        )
        app.state.runner = StructuredCommandRunner(
            cfg,
            app.state.approvals,
            app.state.audit,
            app.state.path_guard,
            app.state.events,
        )
        try:
            yield
        finally:
            conn.close()

    app = FastAPI(
        title="Termux AI Command Center API",
        version=cfg.version,
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityGuardMiddleware, settings=cfg)

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "unknown")
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload(req_id))

    app.include_router(api_router)
    app.include_router(ws_router)
    return app


app = create_app()
