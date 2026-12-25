# Changelog

All notable changes to Termux AI Command Center will be documented in this file.

## [0.2.0-m1] - 2026-12-25
### Added (Milestone 1 — Backend Core, Auth, DB & Termux Bootstrap)
- Shared config and design tokens: `config/app.default.toml`, `config/design-tokens.json`.
- Pinned backend dependencies: `backend/requirements.txt` and `backend/requirements-dev.txt`.
- SQLite WAL database layer (`backend/app/database/`): `0001_initial.sql`, restrictive `0700`/`0600` permissions, forward-only versioned migrator with SHA-256 checksum drift guard, online pre-migration backups, startup crash reconciliation, and retention pruning.
- Core & security layer (`backend/app/core/`, `backend/app/security/`): layered TOML+env config loader, standard error envelope, `SecretRedactor`, `PathGuard` (`realpath` workspace jail + symlink escape blocking), pairing codes (8-char base32, 120s TTL, 5-attempt lockout), SHA-256 Bearer tokens, single-use 30s WebSocket tickets, `Host`/`Origin`/size-cap/CSP middleware, 3-tier `PolicyTier` & argument-bound `ApprovalService`, and suspicious command heuristic inspector.
- Services & API v1 (`backend/app/services/`, `backend/app/api/v1/`, `backend/app/main.py`, `backend/cli.py`): `StructuredCommandRunner` (`shell=False`, timeouts, 512 KiB output cap), `AuditService`, bounded `EventBus`, `/api/v1/health`, `/auth/*`, `/approvals/*`, `/operations/*`, `/security/inspect-command`, `/dashboard/summary`, and ticket-authenticated `/ws/v1/events`.
- Termux scripts: `termux/setup/bootstrap.sh`, `termux/scripts/start-server.sh`, `termux/scripts/pair.sh`.
- Documentation: `docs/INSTALLATION.md` (setup, pairing, backup, rollback).
- Tests: `pytest.ini`, `tests/conftest.py`, unit/integration/security suites (`20 passed in 1.45s`), Bandit (`0 medium/high issues`), live loopback + WS verification (`793 ms` startup, `47.0 MiB` VmRSS on x86_64 Linux).

## [0.1.0-phase0] - 2026-12-24
### Added
- Phase 0 repository skeleton matching modular multi-component layout.
- Required Phase 0 planning deliverables in `docs/`:
  - `REQUIREMENTS.md`
  - `ARCHITECTURE.md`
  - `TECH_STACK.md`
  - `API.md`
  - `DATABASE_SCHEMA.md`
  - `SECURITY_THREAT_MODEL.md`
  - `DEVELOPMENT_ROADMAP.md`
  - `PHASE_0_FEASIBILITY_REPORT.md`
- Executed devbox feasibility checks (Python PTY, SQLite WAL, FastAPI/Uvicorn loopback startup `691 ms` and `40.2 MiB` RSS).
- Documented dependency gap (Starlette `1.10.0` `TestClient` requires `httpx2`; `websockets` not globally preinstalled) and Android 17 memory/PPK/wheel mitigations.
