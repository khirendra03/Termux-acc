# Changelog

All notable changes to Termux AI Command Center will be documented in this file.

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
