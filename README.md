# Termux AI Command Center (`Termux-acc`)

> **A local-first, non-root Android + Web developer workstation powered directly by Termux — no root, no Docker, no cloud server required.**

[![Status](https://img.shields.io/badge/status-Milestone%201%20Complete%20(v0.2.0--m1)-10b981)]()
[![Target](https://img.shields.io/badge/target-Nothing%20A059%20%7C%20Android%2017-6366f1)]()
[![Security](https://img.shields.io/badge/bind-127.0.0.1%20loopback%20only-10b981)]()
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

---

## Table of Contents

- [Overview](#overview)
- [Current Project Status](#current-project-status)
- [Target Environment & Constraints](#target-environment--constraints)
- [System Architecture](#system-architecture)
- [Security Architecture](#security-architecture)
- [12 Core Modules (Phased Releases)](#12-core-modules-phased-releases)
- [UI/UX & Design System](#uiux--design-system)
- [Technology Stack](#technology-stack)
- [Phase 0 & Milestone 1 Measurements](#phase-0-feasibility-measurements)
- [11-Role Engineering Governance](#11-role-engineering-governance)
- [Repository Structure](#repository-structure)
- [Documentation Index](#documentation-index)
- [Development Roadmap](#development-roadmap)
- [Planned Configuration & Setup](#planned-configuration--setup)
- [License](#license)

---

## Overview

**Termux AI Command Center** turns a modern Android phone into a fast, refined, secure software development and automation workstation. **Termux** acts as the authoritative on-device execution host, exposing a strictly authenticated localhost API (`127.0.0.1:8765`) consumed by both:

1. **A Native Android Companion App** (Kotlin + Jetpack Compose + Keystore + Room offline cache + SAF)
2. **A Responsive Mobile-First Web PWA** (React + Vite + TypeScript + Tailwind CSS v4, served directly by FastAPI to save RAM)

All core workflows — dashboard, interactive terminals, local Git, Python project management, file browsing, and logs — work **completely offline**. Online integrations (Gemini API, GitHub REST API, PyPI/Termux mirrors) are optional and degrade gracefully when offline.

---

## Current Project Status

| Phase | Status | Summary |
|---|---|---|
| **Phase 0 — Feasibility & Planning** | **Complete** | Architecture, API contracts, SQLite schema, STRIDE threat model, tech stack, roadmap, feasibility report, and repository scaffold complete. |
| **Milestone 1 (v1.0 MVP)** | **Complete (`v0.2.0-m1`)** | Config & design tokens, SQLite WAL migrations/backups/recovery, auth/pairing/WS tickets, `SecretRedactor`, `PathGuard`, 3-tier `PolicyEngine`, `StructuredCommandRunner`, FastAPI + CLI, Termux bootstrap scripts, `20/20` pytest passing, Bandit `0` medium/high issues, live WS verified (`793 ms` startup, `47.0 MiB` VmRSS on devbox). |
| **Milestone 2 (v1.0 MVP)** | Next Up | Interactive PTY Manager (`M01`), Logs & Notifications (`M11`), React + Vite + Tailwind v4 Web PWA shell & terminal UI. |
| **Milestone 3–4 (v1.0 MVP)** | Planned | AI Assistant (`M02`), Git/GitHub (`M03`), Projects (`M04`), Kotlin Jetpack Compose Android Companion App + on-device Nothing A059 verification. |
| **Phase 2 — v1.5 Dev Tools (M5–M6)** | Planned | Package Manager, Device Monitor, File Manager (+ SAF), API Testing Lab. |
| **Phase 3 — v2.0 Advanced (M7–M8)** | Planned | Automation Studio, Security Center, Plugin & Extension System. |

> **Verification Note:** Milestone 1 backend tests and live loopback WebSocket checks were executed and verified on the Linux `x86_64` devbox. Physical Nothing A059 / Android 17 / Termux ARM64 validation remains a Milestone 4 on-device gate. See [docs/INSTALLATION.md](docs/INSTALLATION.md) for bootstrap and rollback steps.

---

## Target Environment & Constraints

| Constraint | Specification |
|---|---|
| **Primary Device** | Nothing A059 (ARM64 `aarch64`, expected Snapdragon 7s Gen 3 class, 8–12 GB RAM — to be confirmed on-device) |
| **Operating System** | Android 17 (non-root) |
| **Execution Host** | Termux (F-Droid or official GitHub build recommended; legacy Play Store builds are unsupported) |
| **No Root / No Docker** | Zero reliance on `su`, Docker, Kubernetes, or paid cloud hosting for core features |
| **Network Exposure** | `127.0.0.1` loopback only by default; remote LAN access disabled unless explicitly opted in |
| **Termux–Android Boundary** | Installing an APK never grants access to Termux private files. Communication uses authenticated localhost REST/WebSockets plus optional fixed `com.termux.RUN_COMMAND` launcher intents |
| **Android 17 Lifecycle** | Accounts for Android 17 memory limits, Phantom Process Killer (32 child-process cap), Doze mode, battery optimization, scoped storage (SAF), and Termux stop/suspension |
| **Graceful Degradation** | Clients cache read-only state (Room / PWA shell) and clearly display offline/stopped states if Termux is suspended |

---

## System Architecture

```mermaid
flowchart TB
    subgraph Device["Nothing A059 — Android 17 (Non-Root)"]
        subgraph Clients["Client Layer"]
            ANDROID["Android Companion App\n(Kotlin + Jetpack Compose\nKeystore + Room + SAF)"]
            WEB["Responsive Web PWA\n(React + Vite + TS + Tailwind v4)"]
        end

        subgraph Boundary["Authenticated Loopback Boundary (127.0.0.1:8765)"]
            REST["REST /api/v1/*\nBearer Token + Host/Origin/CSRF"]
            WS["WebSockets /ws/v1/*\nSingle-Use 30s Ticket Auth"]
            INTENT["Optional Termux Intent Bridge\n(Fixed Launcher Script Only)"]
        end

        subgraph Termux["Termux Host (Authoritative Execution Layer)"]
            API["FastAPI + Uvicorn\n(Single Async Worker)"]
            AUTH["Auth, Pairing & 3-Tier Policy Guard"]
            EXEC_STRUCT["Structured Command Engine\n(Allowlist + Arg Arrays, shell=False)"]
            EXEC_PTY["Interactive PTY Manager\n(pty.openpty + 256 KiB Ring Buffers)"]
            AI_SVC["AI Layer (Provider-Agnostic\n+ Secret Redactor)"]
            GIT_SVC["Git & GitHub Service"]
            PROJ_SVC["Project & Venv Service"]
            LOG_SVC["Audit, Logs & Notifications"]
            DB[("SQLite (WAL Mode)\nVersioned Migrations")]
            FS[("Allowed Workspace Roots\n~/projects/...")]
            TAPI["termux-api CLI\n(Optional Fallback)"]
        end
    end

    subgraph External["Optional Online Services (Offline-Tolerant)"]
        GEMINI["Gemini API\n(google-genai SDK)"]
        GITHUB["GitHub REST API"]
        PYPI["PyPI / Termux Mirrors"]
    end

    ANDROID --> REST & WS
    ANDROID -.-> INTENT
    WEB --> REST & WS
    REST & WS --> AUTH --> API
    API --> EXEC_STRUCT & EXEC_PTY & AI_SVC & GIT_SVC & PROJ_SVC & LOG_SVC
    EXEC_STRUCT & EXEC_PTY & GIT_SVC & PROJ_SVC --> FS
    EXEC_STRUCT --> TAPI
    API & LOG_SVC --> DB
    AI_SVC -.-> GEMINI
    GIT_SVC -.-> GITHUB
    EXEC_STRUCT -.-> PYPI
```

### Dual Execution Separation (Key Safety Design)

| Property | Interactive Terminal (`EXEC_PTY`) | Structured Command API (`EXEC_STRUCT`) |
|---|---|---|
| **Initiator** | Human user typing in terminal UI | UI buttons, project/git services, approved proposals |
| **Mechanism** | `pty.openpty()` + `bash` (`setsid`) | Allowlisted handler registry + `subprocess` (`shell=False`) |
| **AI Access** | **Forbidden** — AI cannot connect or inject keystrokes | **Proposal-only** — never auto-executes |
| **Raw Shell Strings** | Human session only | **Forbidden** — typed `operation_id` + Pydantic args only |
| **Limits** | Max 4 PTYs, 256 KiB rolling buffer, 30 min idle timeout | Default 60s timeout, 512 KiB stdout/stderr cap |

---

## Security Architecture

Terminal execution is treated as the highest-risk security boundary. Full analysis lives in [docs/SECURITY_THREAT_MODEL.md](docs/SECURITY_THREAT_MODEL.md).

### Three-Tier Execution Policy
| Tier | Badge Color | Examples | Safeguard |
|---|---|---|---|
| **`Read-only`** | Emerald (`#10B981`) | `pwd`, `ls`, `git status`, `logs.tail`, `device.summary` | Approved structured handlers; audit logged |
| **`Controlled`** | Amber (`#F59E0B`) | Create project, create venv, `file.write`, `git.commit`, `pkg.install` | Single-use `approval_id` (120s TTL) bound to canonical args SHA-256 (`428 Precondition Required` until confirmed) |
| **`Restricted`** | Rose (`#F43F5E`) | Delete files/projects, `git reset --hard`, `git push --force`, `pkg.uninstall`, enable plugin | Single-use `approval_id` **+** typed confirmation phrase **+** backup snapshot where applicable |

### Hard Prohibitions
- **No** unrestricted arbitrary shell endpoint.
- **No** `shell=True` in structured command handlers.
- **No** automatic execution of AI-suggested commands or injection into active PTY sessions.
- **No** execution of untrusted downloaded scripts or unverified plugins.
- **No** hardcoded API keys or plaintext secret storage (Android uses **Keystore AES/GCM**; Termux uses `0700`/`0600` files and SHA-256 hashed tokens).

### Mandatory AI Response 4-Part Separation
Every AI response is validated server-side into four distinct fields — `execution_state` is hardcoded by the server and cannot be overridden by the model:
1. **`explanation`** — Clear reasoning, error breakdown, or walkthrough
2. **`suggested_command`** — Read-only proposal with `operation_id`, `policy_tier`, and risk notes
3. **`proposed_file_change`** — Unified diff preview requiring explicit user approval
4. **`execution_state`** — Always `"not_executed"`

### Additional Safeguards
- Strict `Host` allowlist (blocks DNS rebinding) and `Origin` checks (blocks drive-by cross-origin requests).
- Independent REST (`Authorization: Bearer`) and WebSocket auth (single-use 30s `ws_ticket`).
- Strict `os.path.realpath()` workspace containment preventing `../` traversal and symlink escapes.
- Centralized `SecretRedactor` scrubbing keys/tokens before DB writes, log broadcasts, exports, and outbound AI calls.
- Git clone URL scheme allowlist (`https://`, `ssh://`, `git@github.com:`) with `core.hooksPath=/dev/null` on automated operations.
- Zip-slip protection for archive extraction (v1.5) and suspicious command heuristics (`curl|sh`, `rm -rf`, `chmod 777`, etc.).

---

## 12 Core Modules (Phased Releases)

### v1.0 MVP (Phase 1)
| ID | Module | Key Capabilities |
|---|---|---|
| `M00` | **Dashboard & Pairing** | Device health summary, offline banner, quick shortcuts, recent activity, pairing & session revocation |
| `M01` | **Terminal Manager** | Multi-session PTY terminals, resize (`TIOCSWINSZ`), bounded buffers, history, copy/paste, saved insert-only templates |
| `M02` | **AI Terminal Assistant** | Explain commands, generate scripts, debug Python errors, analyze logs, explain Git ops (Gemini initial + offline fallback) |
| `M03` | **GitHub & Git Manager** | Clone repos, browse files, branches/commits/diffs, stage/commit/pull/push, dirty status, GitHub release monitoring |
| `M04` | **Project Manager** | Scaffold Python projects, manage folders, virtualenvs, `requirements.txt` editor, safe run/`pytest` runners |
| `M11` | **Notifications & Logs** | Completion/failure alerts, Android Notification Channels, secret-redacted audit logs, export, rotation/retention |

### v1.5 Developer Tools (Phase 2)
| ID | Module | Key Capabilities |
|---|---|---|
| `M05` | **Package Manager** | Search/install/uninstall/upgrade Termux `pkg` & venv `pip` packages with dependency inspection & dry-run previews |
| `M06` | **Device Monitor** | CPU/RAM/storage/battery (`/proc` + optional `termux-api`), process list, network status, diagnostics |
| `M08` | **File Manager** | Browse permitted workspace roots + Android SAF, paginated editor (256 KiB cap), upload/download, safe extract, search |
| `M09` | **API Testing Lab** | HTTP builder (`GET/POST/PUT/PATCH/DELETE`), redacted auth headers, JSON viewer, collections, history, SSRF warnings |

### v2.0 Advanced Expansion (Phase 3)
| ID | Module | Key Capabilities |
|---|---|---|
| `M07` | **Automation Studio** | Reusable scripts, sequential workflow runner, Doze-aware local scheduler, backups, Git jobs, run logs |
| `M10` | **Security Center** | Secret scanning, dependency vulnerability checks, permission audits, script inspection, suspicious command alerts |
| `M12` | **Plugin & Extension System** | Declarative manifest tools, AI prompt skills, SHA-256 verification, granular permissions, enable/disable toggles |

---

## UI/UX & Design System

Designed as a crisp, modern developer workstation inspired by **Linear**, **Raycast**, and modern IDEs — never a cluttered admin template or generic chatbot.

- **Dark-Mode First + Optional Crisp Light Mode:**
  - Dark surfaces: `#09090B` canvas, `#111114` surface, `#18181D` elevated, `#27272E` hairline borders
  - Light surfaces: `#FAFAFA` canvas, `#FFFFFF` surface, `#E4E4E7` borders
  - Accent: Indigo (`#6366F1` dark / `#4F46E5` light)
- **Typography:** Clean geometric sans (`Inter` / system) paired with `JetBrains Mono` for terminals, logs, diffs, and `tabular-nums` live metrics.
- **Mobile-First Ergonomics:** `44×44dp/px` minimum touch targets, 5-tab bottom navigation (`Dashboard`, `Terminal`, `AI`, `Git`, `Projects`), compact drawer for secondary tools, smooth sheet transitions.
- **Shared Tokens:** Single `config/design-tokens.json` driving both Tailwind CSS v4 (`@theme`) and Jetpack Compose Material 3.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Backend (Termux)** | Python `3.12+`, FastAPI, Uvicorn (single worker), Pydantic v2, WebSockets, HTTPX, SQLite 3 (WAL mode), stdlib `pty`/`termios`/`tomllib`, `cryptography` (via `pkg install python-cryptography`), optional `termux-api` |
| **Web PWA** | React 19, Vite, TypeScript 5.8+, Tailwind CSS v4 (`@tailwindcss/vite`), `@xterm/xterm`, `lucide-react`, TanStack Query v5, `vite-plugin-pwa` |
| **Android App** | Kotlin `2.2.x`, Jetpack Compose + Material 3 (BOM `2026.11`/`2026.12`), Android Keystore (`AES/GCM`), Room, OkHttp, NotificationCompat, SAF |
| **AI Layer** | Provider-agnostic `AIProvider` protocol; **Gemini API** via official `google-genai` SDK (`v1`, configurable `GEMINI_MODEL`) + deterministic offline explainer fallback |
| **VCS** | Git CLI (`shell=False`) + GitHub REST API v3 |
| **Security & QA** | Pytest, HTTPX/HTTPX2, Playwright, Android Instrumentation Tests, Bandit, Gitleaks, Semgrep, `pip-audit` |
| **Packaging** | Gradle (`assembleDebug` / `bundleRelease`), reproducible Termux `bash` bootstrap script |

> **Termux Native Wheel Strategy:** Install `python-cryptography` from Termux `pkg` first and configure the Termux User Repository (`https://termux-user-repository.github.io/pypi/`) for prebuilt ARM64 `pydantic-core` wheels to avoid heavy on-device Rust compilation. Details in [docs/TECH_STACK.md](docs/TECH_STACK.md).

---

## Phase 0 Feasibility Measurements

> **Honesty Disclaimer:** Phase 0 checks were executed on a **Linux `x86_64` Ubuntu 24.04 devbox** (`15 GiB RAM`, `4 vCPUs`) — **not** a physical Nothing A059 / Android 17 device. Physical ARM64 Termux verification is a mandatory Milestone 4 release gate.

| Check | Result | Target Mobile Budget | Status |
|---|---|---|---|
| Python PTY (`pty.openpty` + `TIOCSWINSZ` `24×80` + `setsid` Bash) | `PTY_OK \| 24 80` | Working interactive shell | Verified (Devbox) |
| SQLite WAL + FK + `PRAGMA integrity_check` (`sqlite 3.45.1`) | `wal`, `ok` | Durable crash recovery | Verified (Devbox) |
| FastAPI + Uvicorn startup (`127.0.0.1:18765`, `--ws none`) | **`691 ms`** | `<= 2.0 s` | Verified (Devbox) |
| Loopback auth check (`/secure`) | Unauth **`401`**, Bearer **`200`** | Fail-closed auth | Verified (Devbox) |
| Idle RSS (`VmRSS` from `/proc/<pid>/status`) | **`40.2 MiB`** | `<= 65 MiB` idle / `<= 120 MiB` active | Verified (Devbox) |
| Live WebSocket handshake test | Deferred to M1 venv (`websockets` not globally installed; Starlette `1.10.0` `TestClient` requires `httpx2`) | Verified live auth WS | Queued (M1 Gate) |
| On-device Nothing A059 / Android 17 / Termux checks | Not attached during Phase 0 | Measure RAM, PPK, Doze, `termux-api` | Queued (M4 Gate) |

---

## 11-Role Engineering Governance

| # | Role | Ownership | Core Focus |
|---|---|---|---|
| 1 | System Architect | `docs/`, `config/`, OpenAPI | Architecture, contracts, DB schema, cross-component approvals |
| 2 | Termux Integration Engineer | `termux/` | Bootstrap scripts, Bash/PTY, `termux-api`, resource limits |
| 3 | Python Backend Engineer | `backend/` | FastAPI, SQLite/WAL migrations, WS, pairing, command runner |
| 4 | Web Frontend Engineer | `web/` | React + Vite + TS + Tailwind v4 PWA, design tokens, terminal UI |
| 5 | Android Engineer | `android/` | Kotlin + Jetpack Compose, Keystore, Room, notifications, SAF |
| 6 | AI Integration Engineer | `ai/` | Provider-agnostic adapters (Gemini), prompts, 4-part proposals |
| 7 | Git Integration Engineer | `backend/app/services/git*` | Safe Git CLI wrappers (`shell=False`), GitHub REST API |
| 8 | Automation Engineer | `automation/` | Workflow runner, reusable scripts, Doze-aware scheduler |
| 9 | Security Auditor | `tests/security/`, threat model | Threat modeling, allowlists, redaction, Bandit/Gitleaks/Semgrep |
| 10 | QA Engineer | `tests/{unit,integration,e2e}/` | Pytest, HTTPX, Playwright, Android tests, acceptance checklists |
| 11 | Release Engineer | Gradle, `termux/setup/`, docs | APK/AAB packaging, Termux bootstrap/rollback, changelogs |

*Note: Where parallel multi-agent execution is unavailable, all 11 roles operate sequentially under strict file-boundary ownership.*

---

## Repository Structure

```text
termux-ai-command-center/
├── android/               # Kotlin + Jetpack Compose companion app
│   ├── app/
│   ├── core/
│   └── features/
├── web/                   # React + Vite + TypeScript + Tailwind v4 PWA
│   └── src/
│       ├── components/
│       └── pages/
├── backend/               # FastAPI + SQLite + PTY + Security Engine
│   └── app/
│       ├── api/
│       ├── core/
│       ├── database/
│       ├── security/
│       └── services/
├── termux/                # Bootstrap, launcher, templates, termux-api hooks
│   ├── integrations/
│   ├── scripts/
│   ├── setup/
│   └── templates/
├── ai/                    # Provider-independent AI layer (Gemini initial)
│   ├── prompts/
│   ├── providers/
│   └── tools/
├── automation/            # Workflows & local scheduler (v2.0)
│   ├── scheduler/
│   └── workflows/
├── tests/                 # Automated quality & security suites
│   ├── e2e/
│   ├── integration/
│   ├── security/
│   └── unit/
├── docs/                  # Complete Phase 0 specs & engineering documentation
├── config/                # Shared config defaults & design tokens
├── .env.example           # Safe environment variable template
├── .gitignore
├── CHANGELOG.md
├── LICENSE
└── README.md
```

---

## Documentation Index

| Document | Description |
|---|---|
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Vision, constraints, 11-role matrix, all 12 modules, performance & security NFRs |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture diagrams, Termux–Android boundary, dual execution engine, design tokens |
| [docs/TECH_STACK.md](docs/TECH_STACK.md) | Verified 2026 package versions & Termux ARM64 native wheel installation strategy |
| [docs/API.md](docs/API.md) | `/api/v1` REST & `/ws/v1` contracts, pairing flow, 3-tier `428` approval, AI 4-part schema |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | SQLite WAL ER diagram, migrations, hot backup, crash recovery, retention, Room cache |
| [docs/SECURITY_THREAT_MODEL.md](docs/SECURITY_THREAT_MODEL.md) | Trust boundaries, 12-row STRIDE matrix, suspicious command heuristics, CI gates |
| [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) | Milestones M1–M8 (v1.0 → v1.5 → v2.0), acceptance criteria, quality gate template |
| [docs/PHASE_0_FEASIBILITY_REPORT.md](docs/PHASE_0_FEASIBILITY_REPORT.md) | Executed devbox checks, measured baselines, Android 17 risks, open questions |
| [CHANGELOG.md](CHANGELOG.md) | Release and planning history |

---

## Development Roadmap

1. **Milestone 1 (v1.0):** Backend core, `backend/.venv`, pairing/auth/WS-ticket security, SQLite WAL migrations + hot backup, `SecretRedactor`, path jail, 3-tier `PolicyEngine`, Termux bootstrap scripts.
2. **Milestone 2 (v1.0):** Interactive PTY Manager (`M01`), Logs & Notifications (`M11`), Web PWA foundation (dark/light tokens, responsive bottom nav, `@xterm/xterm` terminal, logs viewer).
3. **Milestone 3 (v1.0):** AI Terminal Assistant (`M02`, Gemini + offline fallback), GitHub & Git Manager (`M03`), Project Manager (`M04`) + Web PWA views.
4. **Milestone 4 (v1.0):** Android Companion App (Kotlin/Compose, Keystore, Room offline cache, notifications, `network_security_config.xml`), full QA/security gate, APK build, on-device Nothing A059 verification.
5. **Milestone 5 (v1.5):** Package Manager (`M05`) & Device Monitor (`M06`).
6. **Milestone 6 (v1.5):** File Manager + Android SAF (`M08`) & API Testing Lab (`M09`).
7. **Milestone 7 (v2.0):** Automation Studio (`M07`).
8. **Milestone 8 (v2.0):** Security Center (`M10`) & Plugin/Extension System (`M12`).

Every milestone must pass an **8-item Quality Gate**: implementation summary, automated tests, security tests, build verification, manual acceptance checklist, known limitations, docs updates, and rollback instructions.

---

## Planned Configuration & Setup

*(Executable setup scripts will be added starting in Milestone 1.)*

Environment variables are documented in [.env.example](.env.example):

```env
TERMUX_CC_HOST=127.0.0.1
TERMUX_CC_PORT=8765
TERMUX_CC_WORKSPACE_ROOT=~/projects
AI_PROVIDER=gemini
GEMINI_API_KEY=
GEMINI_MODEL=
GITHUB_TOKEN=
```

Never commit real `.env` files, API keys, pairing tokens, SQLite databases, or Android signing keystores.

---

## License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.
