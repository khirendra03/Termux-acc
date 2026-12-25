# Termux AI Command Center — Requirements Specification

**Status:** Phase 0 Draft (Pending Approval)  
**Target Device:** Nothing A059 running Android 17 (non-root)  
**Primary Execution Host:** Termux (on-device, `127.0.0.1` loopback by default)  
**Version:** 0.1.0-phase0  
**Last Updated:** 2026-12-24  

---

## 1. Vision & Objectives

Build a production-quality, local-first Android + Web developer workstation that integrates directly with Termux without requiring root access, Docker, Kubernetes, or a cloud backend for core operation. The system gives developers a fast, refined mobile workstation covering interactive shell sessions, structured safe automation, AI-assisted terminal workflows (strictly proposal-only), Git/GitHub management, Python project lifecycle management, and observability.

### Core Principles
1. **Local-first & offline-capable:** Dashboard, projects, local Git, file browsing, logs, and configuration work completely offline.
2. **Non-root, constrained-device engineering:** Designed for Android 17 memory limits, scoped storage, Doze mode, and Termux process lifecycle.
3. **Security by construction:** Strict separation between interactive user-initiated PTY sessions and allowlisted structured command execution. Zero unrestricted arbitrary shell API. Zero AI auto-execution.
4. **Cohesive, crisp UX:** Dark-mode-first developer workstation (Linear / Raycast / modern IDE aesthetic) with optional crisp light mode, shared design tokens across React PWA and Jetpack Compose, monospace tabular metrics, and comfortable mobile touch targets.
5. **Milestone-gated delivery:** No milestone advances without verified tests, security checks, build artifacts, and explicit documentation updates.

---

## 2. Target Environment & Hard Constraints

| Constraint | Requirement |
|---|---|
| Primary hardware | Nothing A059 (ARM64 `aarch64`, expected 8-core Snapdragon 7s Gen 3 class, 8–12 GB RAM variant — **to be confirmed on-device**) |
| OS | Android 17 (non-root; subject to Android 17 memory restrictions & Phantom Process Killer limits) |
| Execution layer | Termux (F-Droid / GitHub build recommended; Play Store builds are legacy/incompatible) |
| Network binding | `127.0.0.1` loopback only by default; remote LAN exposure disabled by default and requires explicit opt-in + TLS warning |
| Root / Containers | Forbidden as a core requirement (`no su`, `no Docker`, `no K8s`) |
| Cloud dependency | Forbidden for core local operation; Gemini API and GitHub REST API are optional online integrations |
| Termux-Android boundary | APK cannot read Termux private files directly; all access flows through authenticated localhost REST/WebSocket API or explicit `Termux:Tasker` / `Termux:RunCommand` intents |
| Storage | Scoped storage + Android Storage Access Framework (SAF) for shared/external folders |
| Graceful degradation | Android app and Web PWA must surface clear offline/stopped/suspended states when Termux backend is unreachable |

---

## 3. Team Roles & Ownership Matrix (11 Senior Roles)

| # | Role | Primary File Ownership | Key Responsibilities |
|---|---|---|---|
| 1 | System Architect | `docs/`, `config/`, OpenAPI schema | Architecture, API contracts, DB schema, cross-component boundaries, change approval |
| 2 | Termux Integration Engineer | `termux/` | Bootstrap scripts, Bash integration, PTY sessions, `termux-api` hooks, resource limits |
| 3 | Python Backend Engineer | `backend/` | FastAPI, SQLite/WAL migrations, WebSockets, pairing/auth tokens, structured command runner |
| 4 | Web Frontend Engineer | `web/` | React + Vite + TS + Tailwind v4 responsive PWA, design tokens, xterm-compatible terminal view |
| 5 | Android Engineer | `android/` | Kotlin + Jetpack Compose app, Keystore, Room offline cache, notifications, SAF |
| 6 | AI Integration Engineer | `ai/` | Provider-agnostic adapter (Gemini first), prompt templates, 4-part structured proposals |
| 7 | Git Integration Engineer | `backend/app/services/git*` | Safe Git CLI wrappers (no `shell=True`), GitHub REST API client, release monitoring |
| 8 | Automation Engineer | `automation/` | Script templates, DAG/sequential workflow runner, local SQLite-backed task scheduler |
| 9 | Security Auditor | `tests/security/`, `docs/SECURITY_THREAT_MODEL.md` | Threat modeling, command allowlist review, secret redaction, Bandit/Gitleaks/Semgrep gates |
| 10 | QA Engineer | `tests/{unit,integration,e2e}/` | Pytest, HTTPX, Playwright, Android instrumentation tests, acceptance checklists |
| 11 | Release Engineer | Gradle configs, `termux/setup/`, `CHANGELOG.md`, `docs/` | APK/AAB packaging, Termux bootstrap/upgrade/rollback scripts, user docs |

> **Operating Note:** Where native parallel multi-agent orchestration is not active, these 11 roles execute sequentially with strict boundary discipline and explicit handoff notes.

---

## 4. Functional Requirements (12 Core Modules)

### Phase 1 — v1.0 MVP
| Module | ID | Requirements | Execution Tiers Used |
|---|---|---|---|
| **Core Auth & Pairing** | M00 | One-time pairing code generation in Termux, explicit Android/Web pairing, Keystore token storage, `Host`/`Origin`/CSRF validation, independent REST + WS auth, session revocation | Controlled / Restricted |
| **Dashboard** | M00-UI | Live/cached device status summary, Termux backend health indicator, quick shortcuts, recent activity feed, offline fallback | Read-only |
| **Terminal Manager** | M01 | Multi-session interactive PTY shells, command history, stdout/stderr streaming with bounded ring buffers, resize (`TIOCSWINSZ`), copy/paste, saved command templates (insert-only or tier-checked) | Interactive PTY + Read-only templates |
| **AI Terminal Assistant** | M02 | Explain commands, generate shell scripts, debug Python tracebacks, analyze logs, suggest fixes, explain Git operations. Every response strictly separated into `Explanation`, `Suggested Command`, `Proposed File Change`, `Execution State` | Read-only (proposals never auto-execute) |
| **GitHub & Git Manager** | M03 | Clone repos (allowlisted URL schemes), browse tracked files, view branches/commits/diffs, stage/commit/pull/push, track dirty status, monitor GitHub releases (online) | Read-only / Controlled / Restricted (force-push, reset, discard) |
| **Project Manager** | M04 | Create/register Python projects within allowed workspace roots, folder scaffolding, virtualenv create/inspect, `requirements.txt` view/edit, safe run/test runners, project templates | Read-only / Controlled / Restricted (delete project) |
| **Notifications & Logs** | M11 | Task completion/failure alerts, Android Notification Channels, structured execution history, warning badges, secret-redacted log viewer, exportable JSON/text logs, log rotation & retention policy | Read-only / Controlled (export/prune) |

### Phase 2 — v1.5 Developer Tools
| Module | ID | Requirements | Execution Tiers Used |
|---|---|---|---|
| **Package Manager** | M05 | Search/inspect/install/uninstall/upgrade Termux `pkg` and project-venv `pip` packages; dependency tree viewer; explicit confirmation + dry-run preview | Read-only / Controlled / Restricted (uninstall) |
| **Device Monitor** | M06 | CPU, RAM, storage, battery/thermal (via `termux-api` where accessible, graceful fallback otherwise), Termux process list, local network status, environment diagnostics | Read-only |
| **File Manager** | M08 | Browse permitted workspace roots + Android SAF folders, create/read/edit text files (paginated/size-capped), upload/download, safe archive extract (zip-slip protected), search, backup/restore | Read-only / Controlled / Restricted (delete/overwrite) |
| **API Testing Lab** | M09 | Local HTTP builder (`GET/POST/PUT/PATCH/DELETE`), custom headers/auth (redacted in logs/history), JSON tree viewer, saved collections, request history, SSRF guard warning for non-loopback targets | Read-only (GET) / Controlled (mutating requests) |

### Phase 3 — v2.0 Advanced Expansion
| Module | ID | Requirements | Execution Tiers Used |
|---|---|---|---|
| **Automation Studio** | M07 | Reusable parameterized scripts, sequential workflow runner, automated backup jobs, automated Git status/sync jobs, local scheduler (Doze-aware, missed-run policy), run logs | Controlled / Restricted |
| **Security Center** | M10 | Python/dependency vulnerability checks (offline cache + online OSV/pip-audit when available), secret scanning (regex + Gitleaks if installed), filesystem permission audits, script inspection, suspicious command warnings | Read-only / Controlled (quarantine/remediate) |
| **Plugin & Extension System** | M12 | Declarative manifest-based local extensions, custom tools, AI prompt skills, granular capability permissions, signature/hash verification, enable/disable toggles (no arbitrary untrusted code execution) | Controlled / Restricted (install/enable) |

---

## 5. Non-Functional Requirements

### 5.1 Performance & Resource Budgets (Initial Targets — To Be Validated on Nothing A059)
| Metric | Target Budget | Notes |
|---|---|---|
| Backend idle RAM (Termux Python/FastAPI) | <= 65 MiB RSS | Measured `40.2 MiB` on x86_64 devbox baseline |
| Backend active RAM (2 PTYs + WS + SQLite) | <= 120 MiB RSS | Bounded ring buffers prevent unbounded growth |
| Interactive PTY buffer per session | 256 KiB rolling ring | Plus max 4 concurrent sessions by default |
| Cold backend startup (`127.0.0.1`) | <= 2.0 s | Measured `691 ms` on x86_64 devbox baseline |
| API local p95 latency (read endpoints) | <= 50 ms | Localhost loopback |
| SQLite DB size (typical active use) | <= 50 MiB | Configurable log retention + rotation |
| On-disk footprint (backend venv + web dist + data) | <= 350 MiB | Excludes user project repos and Termux base |
| Android APK debug/release target size | <= 25 MiB | No bundled heavy runtimes/ML models |
| File preview cap | 256 KiB per page | Paginated loading for larger files |

### 5.2 Security Requirements
- Mandatory three-tier policy: `Read-only`, `Controlled`, `Restricted`.
- Structured command API executes allowlisted argument arrays (`subprocess` with `shell=False`).
- Every `Controlled` and `Restricted` action requires explicit single-use confirmation token (`approval_id`) tied to the exact canonicalized arguments and expiring after 120 seconds.
- `Restricted` actions additionally require typed confirmation phrase (or biometric/device-credential prompt on Android) + automated backup snapshot where applicable.
- Strict path canonicalization (`os.path.realpath`) preventing symlink escape and `../` traversal outside registered workspace roots.
- Secret redaction applied before SQLite audit logging, WebSocket broadcast of logs, AI prompt submission, and log export.

### 5.3 Reliability & Recovery
- SQLite `WAL` mode, `foreign_keys=ON`, `busy_timeout=5000`, startup `PRAGMA integrity_check`.
- Idempotent, forward-only versioned migrations with automatic pre-migration DB backup.
- Graceful handling of interrupted jobs (marked `interrupted` on backend restart).
- Never overwrite user project files or DB during upgrades without explicit consent.

### 5.4 UI/UX & Accessibility Requirements
- Dark-mode-first palette with optional crisp light mode (`prefers-color-scheme` + manual toggle).
- Shared design token source (`config/design-tokens.json`) compiled to Tailwind CSS v4 variables and Compose theme tokens.
- Minimum touch target `44×44dp` (Android) / `44×44px` (mobile web).
- Distinct semantic badges: `Read-only` (slate/emerald), `Controlled` (amber), `Restricted` (rose/red).
- Tabular numerals (`font-variant-numeric: tabular-nums`) for CPU, RAM, latency, timestamps, and counters.
- WCAG AA contrast ratio (>= 4.5:1 for normal text).

---

## 6. Out of Scope (v1.0–v2.0)
- Rooted device operations or kernel modifications.
- Multi-user cloud SaaS hosting or remote multi-tenant relay servers.
- Unsupervised autonomous AI command execution agents.
- Compiling heavy Android APKs natively on-device inside Termux (builds run on host/CI; APK installs on device).
- Arbitrary third-party executable marketplace plugins downloaded without verification.
