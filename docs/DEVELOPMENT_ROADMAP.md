# Termux AI Command Center — Development Roadmap

**Status:** Phase 0 Draft (Pending User Approval)  
**Workflow Rule:** Strictly **one milestone at a time**. Every milestone ends with a working build, executed tests, security checks, docs updates, and rollback notes.

---

## Phase Overview

| Phase | Version | Modules Included | Status |
|---|---|---|---|
| **Phase 0** | Planning | Feasibility, Architecture, API, DB, Threat Model, Roadmap | **Awaiting Approval** |
| **Phase 1 (M1–M4)** | **v1.0 MVP** | Core Auth & Pairing, Dashboard, M01 Terminal, M02 AI Assistant, M03 Git/GitHub, M04 Projects, M11 Logs/Notifications, Android Companion Core | Planned |
| **Phase 2 (M5–M6)** | **v1.5 Dev Tools** | M05 Package Manager, M06 Device Monitor, M08 File Manager (+ SAF), M09 API Testing Lab | Planned |
| **Phase 3 (M7–M8)** | **v2.0 Advanced** | M07 Automation Studio, M10 Security Center, M12 Plugin & Extension System | Planned |

---

## Phase 1 — v1.0 MVP Milestones

### Milestone 1: Backend Core, Auth, DB & Termux Bootstrap
**Deliverables:**
- `backend/.venv` setup + pinned `requirements.txt` (resolve Starlette `httpx2` + `websockets`).
- `config/app.default.toml`, `.env.example`, `config/design-tokens.json`.
- SQLite WAL database + migration runner (`0001_initial.sql`) + backup/integrity/crash-recovery logic.
- Security layer: `Host`/`Origin`/CSRF middleware, pairing code CLI (`termux-cc pair`), Bearer token auth, single-use WS ticket auth, `SecretRedactor`, path jail (`realpath`), 3-tier `PolicyEngine` + `ApprovalService`.
- Structured command runner (`shell=False`, allowlisted registry, timeouts, output caps).
- Termux setup scripts: `termux/setup/bootstrap.sh`, `termux/scripts/start-server.sh` (with RAM/ABI diagnostics).
- **Acceptance Criteria:**
  - Server starts on `127.0.0.1:8765` in < 2s.
  - All auth/pairing/approval/path-jail/redaction unit & security tests pass (100%).
  - Authenticated WebSocket ticket handshake verified live (not skipped).
  - Pre-migration backup & crash-recovery tests pass.
  - `bandit` + `gitleaks` report zero high/critical findings.

### Milestone 2: Interactive Terminal (M01), Logs (M11) & Web PWA Foundation
**Deliverables:**
- `PTYManager` (`pty.openpty`, resize, 256 KiB rolling ring buffer, max 4 sessions, idle timeout, clean shutdown).
- `WS /ws/v1/terminal/{session_id}` + `WS /ws/v1/events`.
- Module 11 Logs & Notifications API (paginated redacted logs, export, retention/prune).
- `web/` scaffold: React + Vite + TypeScript + Tailwind v4 (`@theme` mapped from `config/design-tokens.json`), dark-first + crisp light toggle, `JetBrains Mono` + tabular numerals, responsive mobile bottom nav (`390×844`).
- Pairing screen, Dashboard shell, **Interactive Terminal UI** (`@xterm/xterm`, copy/paste, saved insert-only templates), **Notifications & Logs view**.
- FastAPI serves `web/dist/` cleanly on `127.0.0.1:8765`.
- **Acceptance Criteria:**
  - Real PTY session connects, executes commands, resizes cleanly, enforces output buffer cap & max session limit.
  - Playwright mobile (`390×844`) & desktop tests verify pairing, terminal render, theme toggle, offline banner, and logs viewer.
  - Security test verifies AI/unauthenticated clients cannot connect to PTY WS.

### Milestone 3: AI Assistant (M02), Git/GitHub (M03) & Project Manager (M04)
**Deliverables:**
- `ai/` provider-agnostic interface (`AIProvider`), `GeminiProvider` (`google-genai`), `OfflineRuleExplainer` fallback, secret redaction before egress, strict 4-part schema validator (`explanation`, `suggested_command`, `proposed_file_change`, `execution_state: "not_executed"`).
- `GitService` (safe CLI wrappers, scheme allowlist, `core.hooksPath=/dev/null` on clone/read, status/log/diff/branches/stage/commit/pull/push/reset-hard) + `GitHubClient` (online release monitoring, graceful offline).
- `ProjectService` (scaffold templates, virtualenv create/inspect, `requirements.txt` editor with diff preview, safe run/`pytest` runner, Restricted delete).
- Web PWA views for AI Assistant (clear visual separation of the 4 parts + Copy/Propose), Git Manager, and Project Manager.
- **Acceptance Criteria:**
  - AI responses reject/sanitize malformed outputs and never auto-execute or touch PTYs.
  - Git tests reject `ext::` URLs, path traversal, and enforce `Restricted` approval on `reset-hard`.
  - End-to-end workflow test: create Python project → create venv → run `pytest` → commit via Git → view audit log.

### Milestone 4: Android Companion App (v1.0 MVP) & Release Verification
**Deliverables:**
- `android/` Kotlin + Jetpack Compose project (Gradle Wrapper locked to verified SDK/AGP).
- Shared Material 3 theme compiled from `config/design-tokens.json`.
- Scoped `network_security_config.xml` (cleartext `127.0.0.1`/`localhost` only).
- Android Keystore (`AES/GCM/NoPadding`) pairing token storage.
- Room offline cache + `"Termux Offline"` graceful degradation banner + optional fixed `RUN_COMMAND` launcher intent.
- Notification channels (Task Complete, Failures, Security Alerts).
- Mobile screens: Pairing, Dashboard, Terminal (embedded/native view), AI Assistant, Git, Projects, Logs, Settings.
- Full v1.0 QA pass, `INSTALLATION.md`, `RECOVERY.md`, APK debug build verification, `CHANGELOG.md`.
- **On-Device Gate (Nothing A059 / Android 17):** Run bootstrap script in Termux, verify RAM/CPU/startup measurements, battery/Doze behavior, and PPK status; record real device numbers in docs.

---

## Phase 2 — v1.5 Developer Tools Milestones

### Milestone 5: Package Manager (M05) & Device Monitor (M06)
- Safe Termux `pkg` & venv `pip` wrappers with dry-run previews and `Controlled`/`Restricted` tiers.
- CPU/RAM/storage/battery monitor (`/proc` + optional `termux-api` graceful fallback), process list, diagnostics.
- Tabular-numeral live sparklines/cards in Web PWA & Android.

### Milestone 6: File Manager (M08) & API Testing Lab (M09)
- Paginated workspace file browser, editor (256 KiB cap/page), upload/download, zip-slip-safe extract, backup/restore.
- Android SAF (`OpenDocumentTree`) integration for importing/exporting shared files.
- HTTP builder (`GET/POST/PUT/PATCH/DELETE`), redacted headers/history, JSON tree viewer, collections, SSRF warnings.

---

## Phase 3 — v2.0 Advanced Expansion Milestones

### Milestone 7: Automation Studio (M07)
- Parameterized script templates, sequential workflow runner, automated backup/Git jobs, Doze-aware local scheduler (`misfire_policy`), run logs & notifications.

### Milestone 8: Security Center (M10) & Plugin System (M12)
- Secret scanning (built-in regex + optional Gitleaks), dependency vuln audit (offline cache + online OSV/`pip-audit`), filesystem permission audits, suspicious command inspector.
- Declarative manifest-based local extensions, SHA-256 verification, granular permissions, `Restricted` enable gate, AI prompt skill loader.

---

## Mandatory Quality Gate Template (Every Milestone)
1. Implementation summary (changed files & role handoffs).
2. Actual automated test results (exact commands & pass/fail counts).
3. Security test results (dynamic suite + static scan output).
4. Build verification (backend check, `vite build`, Gradle `assembleDebug`).
5. Manual acceptance checklist (including any physical-device items still pending).
6. Known defects and limitations.
7. Documentation updates (`API.md`, `CHANGELOG.md`, etc.).
8. Recovery or rollback instructions.
