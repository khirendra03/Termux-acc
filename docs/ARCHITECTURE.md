# Termux AI Command Center — System Architecture

**Status:** Phase 0 Draft (Pending Approval)  
**Version:** 0.1.0-phase0  
**Last Updated:** 2026-12-24  

---

## 1. High-Level Architecture

The Termux AI Command Center uses a strict **local-first client-host architecture** where **Termux** is the authoritative backend execution host, and both the **Android Companion App (Kotlin + Jetpack Compose)** and the **Responsive Web PWA (React + Vite + Tailwind)** are authenticated local clients communicating over `127.0.0.1`.

```mermaid
flowchart TB
    subgraph Device["Nothing A059 — Android 17 (Non-Root)"]
        subgraph Clients["Client Layer"]
            ANDROID["Android Companion App\n(Kotlin + Jetpack Compose\nKeystore + Room + SAF)"]
            WEB["Responsive Web PWA\n(React + Vite + TypeScript\nTailwind v4)"]
        end

        subgraph Boundary["Authenticated Loopback Boundary (127.0.0.1)"]
            REST["REST API /api/v1/*\nBearer Token + Host/Origin/CSRF"]
            WS["WebSockets /ws/v1/*\nEphemeral WS Ticket Auth"]
            INTENT["Optional Termux Intent Bridge\n(Termux:RunCommand / Start Service)"]
        end

        subgraph Termux["Termux Host (Authoritative Execution Layer)"]
            API["FastAPI + Uvicorn\n(Async Single-Worker ASGI)"]
            AUTH["Auth & Pairing Guard\n(Token Hash + Revocation + Policy)"]
            EXEC_STRUCT["Structured Command Engine\n(Allowlist + Arg Arrays, shell=False)"]
            EXEC_PTY["Interactive PTY Manager\n(pty.openpty + Ring Buffers)"]
            AI_SVC["AI Service Layer\n(Provider Interface + Redactor)"]
            GIT_SVC["Git & GitHub Service"]
            PROJ_SVC["Project & Venv Service"]
            LOG_SVC["Logs, Audit & Notifications"]
            DB[("SQLite (WAL Mode)\nVersioned Migrations")]
            FS[("Allowed Workspace Roots\n$HOME/projects/...")]
            TAPI["termux-api CLI\n(Optional, Graceful Fallback)"]
        end
    end

    subgraph External["Optional Online Services (Offline-Tolerant)"]
        GEMINI["Gemini API\n(google-genai SDK)"]
        GITHUB["GitHub REST API"]
        PYPI["PyPI / Termux pkg Mirrors"]
    end

    ANDROID -->|REST + WS| REST
    ANDROID -->|REST + WS| WS
    ANDROID -.->|Start/Stop Hint| INTENT
    WEB -->|REST + WS| REST
    WEB -->|REST + WS| WS

    REST --> AUTH
    WS --> AUTH
    AUTH --> API
    API --> EXEC_STRUCT
    API --> EXEC_PTY
    API --> AI_SVC
    API --> GIT_SVC
    API --> PROJ_SVC
    API --> LOG_SVC

    EXEC_STRUCT --> FS
    EXEC_PTY --> FS
    EXEC_STRUCT --> TAPI
    GIT_SVC --> FS
    PROJ_SVC --> FS
    API --> DB
    LOG_SVC --> DB

    AI_SVC -.->|Online + User Consent| GEMINI
    GIT_SVC -.->|Online| GITHUB
    EXEC_STRUCT -.->|Online + Approved| PYPI
```

---

## 2. Core Architectural Boundaries

### 2.1 Termux-to-Android Isolation Boundary
Android sandboxing isolates Termux's private filesystem (`/data/data/com.termux/files/home`) from third-party APKs.
- **Authoritative path:** Localhost HTTP/WebSocket on `127.0.0.1:8765` (configurable port in `config/app.default.toml`).
- **Cleartext localhost policy:** Android app includes a scoped `network_security_config.xml` permitting cleartext **only** to `127.0.0.1` and `localhost` — all other hosts require HTTPS.
- **Optional intent bridge:** Android app can dispatch a `com.termux.RUN_COMMAND` intent (if the user installs and authorizes `RUN_COMMAND` permission in Termux) strictly to run a pre-installed, fixed bootstrap launcher (`~/.termux-cc/start-server.sh`). It never passes arbitrary user or AI strings via intents.
- **SAF integration:** External shared files (e.g., `Documents/`, `Download/`) are accessed via Android Storage Access Framework in the Android app and explicitly copied/imported into the backend workspace via authenticated upload endpoints when needed by Termux tools.

### 2.2 Dual Execution System Separation (Critical Safety Boundary)

The system strictly separates **interactive shell access** from **structured programmatic operations**:

| Aspect | Interactive Terminal (`EXEC_PTY`) | Structured Command API (`EXEC_STRUCT`) |
|---|---|---|
| **Initiator** | Direct human user typing into terminal UI | UI actions, workflow engine, approved action proposals |
| **Mechanism** | `pty.openpty()` + `bash` child process in new session (`setsid`) | Allowlisted handler registry + `asyncio.create_subprocess_exec(*argv)` (`shell=False`) |
| **AI Access** | **Strictly prohibited.** AI cannot inject keystrokes, attach, or write to any PTY | **Proposal-only.** AI produces structured proposal JSON; user must approve via UI |
| **Arbitrary Strings** | Human-controlled shell only | **Forbidden.** Every command maps to a typed `operation_id` + Pydantic-validated parameters |
| **Limits** | Max 4 concurrent sessions, 256 KiB rolling ring buffer/session, idle timeout (default 30m) | Per-op timeout (default 60s), stdout/stderr cap (512 KiB), single-use `approval_id` for Controlled/Restricted |
| **Audit** | Session start/end, exit code, size, owner device (no keystroke logging of passwords) | Full structured record: `operation_id`, redacted args, tier, approver device, exit code, duration |

### 2.3 Three-Tier Execution Policy Engine

Every structured operation declares an immutable `policy_tier`:

```mermaid
flowchart LR
    REQ["API Operation Request"] --> VAL["Pydantic Arg Validation\n+ Path Boundary Check"]
    VAL --> TIER{"Policy Tier"}
    TIER -->|Read-only| RUN["Execute Immediately\n(Audit Log)"]
    TIER -->|Controlled| CONF{"Valid Single-Use\napproval_id?"}
    TIER -->|Restricted| STRICT{"Valid approval_id +\nTyped Phrase + Backup?"}
    CONF -->|No| PROP["Return 428 Precondition\n+ Pending Approval Record"]
    CONF -->|Yes| RUN
    STRICT -->|No| PROP2["Return 428 Precondition\n+ Impact Preview + Backup Plan"]
    STRICT -->|Yes| RUN
```

- **`Read-only`:** No mutation of files, packages, Git history, or external state (e.g., `git.status`, `project.list`, `logs.tail`, `device.summary`).
- **`Controlled`:** Reversible or scoped mutation (e.g., `project.create`, `venv.create`, `file.write`, `git.commit`, `pkg.install`).
- **`Restricted`:** Destructive, irreversible, or high-impact mutation (e.g., `file.delete`, `project.delete`, `git.reset_hard`, `git.force_push`, `pkg.uninstall`, `plugin.enable`, `permissions.chmod`).

### 2.4 AI Response 4-Part Separation Contract

All AI provider outputs are parsed and validated into a strict Pydantic schema before returning to clients. Unstructured markdown fallbacks never bypass the schema:
1. `explanation`: Plain-language reasoning, root-cause analysis, or step-by-step walkthrough.
2. `suggested_command`: Optional structured proposal (`command_display`, `operation_id`, `args`, `policy_tier`, `risk_notes`) — rendered read-only with a **Copy** or **Propose via Policy Engine** button. Never auto-executed.
3. `proposed_file_change`: Optional array of `{ path, unified_diff, summary, requires_approval: true }` — rendered in a diff preview panel before any explicit apply.
4. `execution_state`: Hardcoded server-side as `"not_executed"` on every AI response (cannot be forged by the model).

### 2.5 Provider-Independent AI Layer (`ai/`)
- Abstract base protocol `AIProvider`:
  - `analyze(request: AIAnalysisRequest, context: RedactedContext) -> AIStructuredResponse`
  - `health_check() -> ProviderHealth`
- Initial concrete adapter: `GeminiProvider` (using `google-genai` SDK via user-configured `GEMINI_API_KEY` env var or backend secret store).
- Future adapters (drop-in, zero core changes): `LocalOpenAICompatibleProvider` (e.g., llama.cpp / Ollama over localhost), `AnthropicProvider`, `OfflineRuleExplainer` (zero-network deterministic fallback explaining common error codes & Git commands).

### 2.6 Single Source of Truth for Configuration
- `config/app.default.toml` — committed defaults (bind host, port, limits, retention, allowed workspace roots, timeouts).
- `~/.config/termux-cc/config.toml` (mode `0600`) — user overrides on device.
- Environment variables (`TERMUX_CC_*`, `GEMINI_API_KEY`, `GITHUB_TOKEN`) — highest precedence for secrets and runtime overrides.
- `config/design-tokens.json` — shared visual design tokens consumed by both Web (`web/`) and Android (`android/`).

### 2.7 Offline & Graceful Degradation Strategy
- **Android Room Cache:** Caches dashboard snapshot, project metadata, recent logs, Git repo list, and AI conversation history (redacted) so opening the app while Termux is stopped still shows useful last-known state with a clear `"Termux Backend Offline"` banner and a `"Start Termux"` action (via `RUN_COMMAND` intent or copyable command).
- **Web PWA Service Worker:** Caches the static app shell (`index.html`, JS/CSS/fonts/icons) for instant offline boot; API failures trigger typed offline banners rather than blank screens.
- **Network Detector:** Backend checks connectivity lazily per online feature (GitHub, PyPI, Gemini, vuln checks) with short timeouts (5s connect / 15s read) so offline operations never stall.

### 2.8 Web Hosting Topology
- In production on Termux, FastAPI serves the compiled static `web/dist/` bundle on `http://127.0.0.1:8765/` alongside `/api/v1/*` and `/ws/v1/*`. This avoids running a second Node.js server on-device, saving ~60–120 MiB RAM!
- During desktop development, Vite dev server proxies `/api` and `/ws` to Uvicorn.

### 2.9 Modular Backend Layout
```text
backend/app/
├── main.py          # FastAPI factory, lifespan, middleware, static PWA mount
├── core/            # Settings loader, error envelope, logging, event bus
├── security/        # Auth, pairing, WS tickets, Host/Origin/CSRF, redactor, path guard, policy engine
├── database/        # SQLite WAL connection pool, migration runner, integrity checks, backup/restore
├── services/        # pty_manager, command_runner, ai_bridge, git_service, github_client, project_service, log_service
└── api/v1/          # Thin versioned routers matching docs/API.md
```

---

## 3. Design System & Shared UI Tokens

- **Aesthetic:** Linear / Raycast / modern IDE — refined dark-mode-first (`#09090B` canvas, `#111114` surface, `#18181D` elevated, subtle `#27272E` hairline borders), optional crisp light mode (`#FAFAFA` canvas, `#FFFFFF` surface, `#E4E4E7` border).
- **Accents & Semantics:**
  - Primary Accent: Electric Indigo / Cyan (`#6366F1` dark / `#4F46E5` light)
  - `Read-only`: `#10B981` (Emerald)
  - `Controlled`: `#F59E0B` (Amber)
  - `Restricted`: `#F43F5E` (Rose)
  - Info: `#38BDF8` (Sky)
- **Typography:**
  - UI Sans: `Inter` / system geometric sans
  - Code/Terminal/Logs: `JetBrains Mono` (bundled subset WOFF2 / TTF or fallback monospace)
  - Metrics: `tabular-nums` on all numeric readouts
- **Mobile Navigation:** 5-tab bottom bar for v1.0 primary modules (`Dashboard`, `Terminal`, `AI`, `Git`, `Projects`) + compact drawer/sheet for `Notifications & Logs`, `Settings`, and v1.5/v2.0 modules.

---

## 4. OpenAPI & Shared Contract Strategy
- FastAPI auto-generates `/api/v1/openapi.json` from Pydantic v2 models (single source of truth).
- During CI/build, TypeScript types (`web/src/api/schema.ts`) and Kotlin DTO verification fixtures are derived from the exported OpenAPI spec.
- Breaking API changes require bumping the API version prefix (`/api/v2`) or adding backward-compatible optional fields.
