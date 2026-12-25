# Termux AI Command Center — API Contract Specification

**Status:** Phase 0 Draft (Pending Approval)  
**API Version:** `v1`  
**Base URL:** `http://127.0.0.1:8765/api/v1`  
**WebSocket Base:** `ws://127.0.0.1:8765/ws/v1`  
**OpenAPI Source of Truth:** Generated dynamically at `/api/v1/openapi.json` (auth-exempt in dev only; auth-gated or static export in production)  

---

## 1. Security, Headers & Authentication Rules

### 1.1 Mandatory Request Protections
Every request (REST and WS) is validated by backend middleware:
- **`Host` header allowlist:** Only `127.0.0.1:8765`, `localhost:8765` (configured port). Rejects DNS rebinding attacks with `400 Bad Request`.
- **`Origin` validation:** Mutating REST requests (`POST/PUT/PATCH/DELETE`) and WebSocket upgrades must have either an exact allowlisted origin (`http://127.0.0.1:8765`, `http://localhost:8765`) or no `Origin` header (native Android OkHttp client). Foreign browser origins receive `403 Forbidden`.
- **CSRF defense:** Browser sessions using cookies (if enabled) must also pass `X-CSRF-Token`; default native/SPA API calls use `Authorization: Bearer <access_token>` (not vulnerable to ambient cookie CSRF).
- **Rate limiting:** Pairing endpoint limited to 5 attempts/minute with exponential lockout.

### 1.2 Independent REST & WebSocket Auth
- **Pairing flow (one-time):**
  1. Termux CLI (`termux-cc pair`) prints a 6-digit/base32 short-lived pairing code (`TTL=120s`, stored hashed in SQLite).
  2. Client calls `POST /api/v1/auth/pair` with `{ pairing_code, device_name, client_type }`.
  3. Backend issues a device-scoped `access_token` (256-bit CSPRNG, stored as SHA-256 hash in DB; plaintext returned **once**) and stores client record in `paired_devices`.
- **REST endpoints:** Require `Authorization: Bearer <access_token>` (except `GET /health` and `POST /auth/pair`).
- **WebSocket endpoints:** Do **not** accept long-lived tokens in URL query strings! Client first calls `POST /api/v1/auth/ws-ticket` (authenticated REST) to receive a single-use `ws_ticket` (`TTL=30s`), then connects to `/ws/v1/...?ticket=<ws_ticket>`.

### 1.3 Standard Error Envelope
```json
{
  "error": {
    "code": "APPROVAL_REQUIRED",
    "message": "Operation 'git.reset_hard' requires explicit user approval.",
    "policy_tier": "restricted",
    "approval_id": "apr_01J...",
    "request_id": "req_01J...",
    "details": {}
  }
}
```

### 1.4 Three-Tier Approval Protocol
For any `Controlled` or `Restricted` structured operation:
1. Client sends request **without** `approval_id` → Backend validates args & path boundaries, stores a pending record in `approval_requests`, and returns `428 Precondition Required` with `{ approval_id, policy_tier, canonical_command_preview, impact_summary, confirmation_phrase, expires_at }`.
2. User explicitly confirms in UI (`Controlled`: confirm tap; `Restricted`: confirm tap + exact `confirmation_phrase`).
3. Client calls `POST /api/v1/approvals/{approval_id}/confirm` (optional `confirmation_phrase`) → marks approved (single-use, 120s TTL).
4. Client retries the original request with header `X-Approval-Id: <approval_id>` (or body field) → Backend verifies exact SHA-256 hash match of canonicalized arguments, marks approval `consumed`, executes via `subprocess` (`shell=False`), and logs audit record.

---

## 2. Core Endpoints Overview (All 12 Modules)

### 2.1 Health, Auth & Pairing (v1.0)
| Method | Path | Tier | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public (minimal) | Liveness check (`{ status, version, uptime_s }` — no secrets/paths) |
| `POST` | `/auth/pair` | Pairing Code | Exchange one-time code for device `access_token` |
| `POST` | `/auth/ws-ticket` | Read-only | Mint single-use 30s WebSocket auth ticket |
| `GET` | `/auth/devices` | Read-only | List paired devices & last seen timestamps |
| `DELETE` | `/auth/devices/{device_id}` | Restricted | Revoke a paired device token immediately |
| `POST` | `/approvals/{approval_id}/confirm` | Controlled | Approve a pending Controlled/Restricted action |
| `GET` | `/dashboard/summary` | Read-only | Aggregated health, active sessions, recent jobs, alerts |

### 2.2 Module 01 — Interactive Terminal Manager (v1.0)
| Method | Path | Tier | Purpose |
|---|---|---|---|
| `GET` | `/terminal/sessions` | Read-only | List active/closed PTY sessions |
| `POST` | `/terminal/sessions` | Controlled | Spawn new isolated user PTY (`cwd`, `cols`, `rows`) |
| `DELETE` | `/terminal/sessions/{session_id}` | Controlled | Terminate PTY process group cleanly |
| `GET` | `/terminal/sessions/{session_id}/buffer` | Read-only | Fetch bounded tail snapshot (max 256 KiB) |
| `GET` | `/terminal/templates` | Read-only | List saved command templates (insert-only) |
| `POST` | `/terminal/templates` | Controlled | Create/update saved template |
| `WS` | `/ws/v1/terminal/{session_id}?ticket=...` | Interactive PTY | Bidirectional terminal I/O + JSON resize frame `{ "type": "resize", "cols": 80, "rows": 24 }`. **AI cannot connect here.** |

### 2.3 Module 02 — AI Terminal Assistant (v1.0)
| Method | Path | Tier | Purpose |
|---|---|---|---|
| `GET` | `/ai/providers` | Read-only | List configured providers & availability (no keys exposed) |
| `POST` | `/ai/analyze` | Read-only | Submit redacted question/error/log/command; returns 4-part structured response |
| `GET` | `/ai/conversations` | Read-only | List saved redacted AI history |
| `GET` | `/ai/conversations/{id}` | Read-only | Fetch conversation turns |
| `DELETE` | `/ai/conversations/{id}` | Controlled | Delete conversation |

**Mandatory AI Response Payload:**
```json
{
  "id": "ai_01J...",
  "provider": "gemini",
  "model": "configured-model-id",
  "explanation": "The command failed because...",
  "suggested_command": {
    "command_display": "git status --short",
    "operation_id": "git.status",
    "args": { "repo_id": "prj_123" },
    "policy_tier": "read_only",
    "risk_notes": "Inspects working tree only; no files modified."
  },
  "proposed_file_change": [
    {
      "path": "src/app.py",
      "unified_diff": "--- a/src/app.py\n+++ b/src/app.py\n...",
      "summary": "Handle empty payload before JSON parsing.",
      "requires_approval": true
    }
  ],
  "execution_state": "not_executed",
  "redactions_applied": 1,
  "created_at": "2026-12-24T18:00:00Z"
}
```
> **Invariant:** `execution_state` is always hardcoded to `"not_executed"` by the backend server regardless of model output.

### 2.4 Module 03 — GitHub & Git Manager (v1.0)
| Method | Path | Tier | Purpose |
|---|---|---|---|
| `GET` | `/git/repos` | Read-only | List registered repos inside workspace roots |
| `POST` | `/git/repos/clone` | Controlled | Clone allowlisted HTTPS/SSH repo URL into workspace |
| `GET` | `/git/repos/{repo_id}/status` | Read-only | Branch, staged/unstaged/untracked changes |
| `GET` | `/git/repos/{repo_id}/log` | Read-only | Paginated commit history |
| `GET` | `/git/repos/{repo_id}/diff` | Read-only | Diff preview (size-capped) |
| `GET` | `/git/repos/{repo_id}/branches` | Read-only | List local/remote branches |
| `POST` | `/git/repos/{repo_id}/stage` | Controlled | Stage specific validated relative paths |
| `POST` | `/git/repos/{repo_id}/commit` | Controlled | Create commit with message |
| `POST` | `/git/repos/{repo_id}/pull` | Controlled | Fast-forward/pull updates |
| `POST` | `/git/repos/{repo_id}/push` | Controlled | Standard push (non-force) |
| `POST` | `/git/repos/{repo_id}/reset-hard` | Restricted | Hard reset with backup stash/reflog preview |
| `GET` | `/git/github/releases` | Read-only | Fetch tracked repo releases (offline-graceful) |

### 2.5 Module 04 — Project Manager (v1.0)
| Method | Path | Tier | Purpose |
|---|---|---|---|
| `GET` | `/projects` | Read-only | List registered Python projects |
| `POST` | `/projects` | Controlled | Scaffold new project from allowlisted template |
| `GET` | `/projects/{id}` | Read-only | Metadata, virtualenv state, detected entrypoints |
| `POST` | `/projects/{id}/venv` | Controlled | Create isolated virtualenv |
| `GET` | `/projects/{id}/requirements` | Read-only | Read `requirements.txt` |
| `PUT` | `/projects/{id}/requirements` | Controlled | Update `requirements.txt` (diff preview) |
| `POST` | `/projects/{id}/run` | Controlled | Run allowlisted entrypoint or `pytest` target (bounded timeout/output) |
| `DELETE` | `/projects/{id}` | Restricted | Remove project directory (requires confirmation phrase + backup option) |

### 2.6 Module 11 — Notifications & Logs (v1.0)
| Method | Path | Tier | Purpose |
|---|---|---|---|
| `GET` | `/logs` | Read-only | Paginated, redacted execution & audit logs (filter by module/level/tier) |
| `GET` | `/logs/export` | Controlled | Export redacted logs (`json` or `ndjson`) |
| `POST` | `/logs/prune` | Restricted | Manually prune logs older than retention window |
| `GET` | `/notifications` | Read-only | List unread/recent alerts |
| `POST` | `/notifications/{id}/read` | Read-only | Mark notification read |
| `WS` | `/ws/v1/events?ticket=...` | Read-only | Live stream of task status, job completion, alerts, health metrics |

### 2.7 v1.5 Developer Tools (Planned Contracts)
- **Module 05 (Package Manager):** `GET /packages/pkg/search`, `POST /packages/pkg/install` (`Controlled`), `POST /packages/pkg/uninstall` (`Restricted`), `GET /packages/pip/{project_id}`, `POST /packages/pip/{project_id}/install` (`Controlled`).
- **Module 06 (Device Monitor):** `GET /device/metrics` (CPU/RAM/storage/battery with `source: "proc"|"termux-api"|"unavailable"`), `GET /device/processes`, `GET /device/diagnostics`.
- **Module 08 (File Manager):** `GET /files/list`, `GET /files/read` (paginated, max 256 KiB), `PUT /files/write` (`Controlled`), `POST /files/upload` (`Controlled`), `GET /files/download`, `POST /files/extract` (`Controlled`, zip-slip protected), `DELETE /files/entry` (`Restricted`), `GET /files/search`.
- **Module 09 (API Testing Lab):** `POST /apilab/execute` (`Read-only` for GET/HEAD, `Controlled` for mutating; secret headers redacted), `GET/POST /apilab/collections`, `GET /apilab/history`.

### 2.8 v2.0 Advanced Expansion (Planned Contracts)
- **Module 07 (Automation Studio):** `GET/POST /automation/workflows`, `POST /automation/workflows/{id}/run` (`Controlled`/`Restricted`), `GET/POST /automation/schedules`, `GET /automation/runs`.
- **Module 10 (Security Center):** `POST /security/scan/secrets`, `POST /security/scan/dependencies`, `GET /security/audit/permissions`, `GET /security/findings`.
- **Module 12 (Plugin & Extension System):** `GET /plugins`, `POST /plugins/{id}/enable` (`Restricted`, requires hash/permission review), `POST /plugins/{id}/disable` (`Controlled`).

---

## 3. Versioning & Deprecation Policy
- Path prefix `/api/v1/` guarantees stability across v1.0, v1.5, and v2.0 minor releases.
- Additive optional fields are allowed within `v1`.
- Breaking schema removals/renames require `/api/v2/` with at least one milestone of deprecation warning headers (`Deprecation: true`).
