# Termux AI Command Center — Database Schema & Migration Strategy

**Status:** Phase 0 Draft (Pending Approval)  
**Engine:** SQLite 3 (WAL mode, `foreign_keys=ON`, `busy_timeout=5000`)  
**DB Location (Termux):** `~/.local/share/termux-cc/command_center.db` (dir mode `0700`, file mode `0600`)  
**Client Offline Cache (Android):** Room SQLite (subset mirror, never stores backend plaintext secrets)  

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
    PAIRED_DEVICES ||--o{ COMMAND_AUDIT_LOGS : initiates
    PAIRED_DEVICES ||--o{ APPROVAL_REQUESTS : requests
    PAIRED_DEVICES ||--o{ TERMINAL_SESSIONS : owns
    PROJECTS ||--o{ GIT_REPOS : links
    PROJECTS ||--o{ JOB_RUNS : runs
    AUTOMATION_WORKFLOWS ||--o{ AUTOMATION_SCHEDULES : schedules
    AUTOMATION_WORKFLOWS ||--o{ JOB_RUNS : executes
    AI_CONVERSATIONS ||--o{ AI_MESSAGES : contains
    API_COLLECTIONS ||--o{ API_REQUESTS : groups

    PAIRED_DEVICES {
        text id PK
        text device_name
        text client_type
        text token_hash UK
        text created_at
        text last_seen_at
        text revoked_at
    }
    APPROVAL_REQUESTS {
        text id PK
        text device_id FK
        text operation_id
        text policy_tier
        text args_canonical_json
        text args_sha256
        text impact_summary
        text confirmation_phrase
        text status
        text expires_at
        text consumed_at
    }
    COMMAND_AUDIT_LOGS {
        integer id PK
        text request_id
        text device_id FK
        text module
        text operation_id
        text policy_tier
        text args_redacted_json
        text approval_id
        integer exit_code
        integer duration_ms
        text status
        text created_at
    }
    TERMINAL_SESSIONS {
        text id PK
        text device_id FK
        text title
        text cwd
        integer cols
        integer rows
        integer pid
        text status
        text created_at
        text closed_at
    }
    PROJECTS {
        text id PK
        text name
        text root_path UK
        text template
        text python_version
        text venv_path
        text created_at
        text updated_at
    }
    GIT_REPOS {
        text id PK
        text project_id FK
        text local_path UK
        text remote_url
        text default_branch
        text github_owner_repo
        text last_synced_at
    }
    AI_CONVERSATIONS {
        text id PK
        text title
        text provider
        text model
        text created_at
        text updated_at
    }
    AI_MESSAGES {
        text id PK
        text conversation_id FK
        text role
        text explanation
        text suggested_command_json
        text proposed_file_changes_json
        text execution_state
        integer redactions_applied
        text created_at
    }
    JOB_RUNS {
        text id PK
        text project_id FK
        text workflow_id FK
        text module
        text operation_id
        text status
        integer exit_code
        text output_excerpt_redacted
        text started_at
        text finished_at
    }
    AUTOMATION_WORKFLOWS {
        text id PK
        text name
        text steps_json
        text max_tier
        integer enabled
        text created_at
    }
    AUTOMATION_SCHEDULES {
        text id PK
        text workflow_id FK
        text cron_expr
        text misfire_policy
        text next_run_at
        text last_run_at
        integer enabled
    }
    API_COLLECTIONS {
        text id PK
        text name
        text created_at
    }
    API_REQUESTS {
        text id PK
        text collection_id FK
        text method
        text url
        text headers_redacted_json
        text body_redacted
        text created_at
    }
```

---

## 2. Core Table Definitions (Migration `0001_initial.sql` — v1.0)

Additional v1.0 tables:
- `schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum_sha256 TEXT NOT NULL, applied_at TEXT NOT NULL)`
- `pairing_codes(id TEXT PRIMARY KEY, code_hash TEXT NOT NULL, attempts INTEGER DEFAULT 0, expires_at TEXT NOT NULL, consumed_at TEXT)`
- `ws_tickets(ticket_hash TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES paired_devices(id), scope TEXT NOT NULL, expires_at TEXT NOT NULL, consumed_at TEXT)`
- `command_templates(id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL, command_preview TEXT NOT NULL, description TEXT, created_at TEXT NOT NULL)`
- `notifications(id TEXT PRIMARY KEY, level TEXT NOT NULL, module TEXT NOT NULL, title TEXT NOT NULL, message_redacted TEXT NOT NULL, related_job_id TEXT, read_at TEXT, created_at TEXT NOT NULL)`
- `app_settings(key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL)`

### v1.5 Migration (`0002_dev_tools.sql`)
- `api_collections`, `api_requests`, `api_history` (secret headers scrubbed on insert)
- `device_metric_samples` (bounded ring/retention, max 24h at 1-min intervals = 1,440 rows)

### v2.0 Migration (`0003_advanced.sql`)
- `automation_workflows`, `automation_schedules`
- `security_findings(id, scan_type, severity, target_path, rule_id, summary_redacted, status, created_at)`
- `plugins(id, name, version, manifest_json, sha256_hash, capabilities_json, enabled, installed_at)`

---

## 3. Essential Indexes
- `idx_audit_created_at ON command_audit_logs(created_at DESC)`
- `idx_audit_module_tier ON command_audit_logs(module, policy_tier)`
- `idx_notifications_unread ON notifications(read_at, created_at DESC)`
- `idx_approvals_status_exp ON approval_requests(status, expires_at)`
- `idx_jobs_status ON job_runs(status, started_at DESC)`
- `idx_ai_messages_conv ON AI_MESSAGES(conversation_id, created_at ASC)`

---

## 4. Migration, Backup & Recovery Strategy

### 4.1 Forward-Only Versioned Migrations
1. Migrations live in `backend/app/database/migrations/NNNN_<name>.sql` with immutable SHA-256 checksums.
2. On startup, the migration runner:
   - Runs `PRAGMA integrity_check;` (if corrupted, enters safe recovery mode and refuses writes).
   - Creates a timestamped hot backup using SQLite's online backup API (`source.backup(dest)`) into `~/.local/share/termux-cc/backups/pre_mig_vN_<ts>.db` **before** applying pending migrations.
   - Applies each pending migration inside an explicit transaction (`BEGIN IMMEDIATE ... COMMIT`).
   - Validates checksum match for already-applied migrations (detects tampering/drift).
   - Never drops user tables or overwrites user data without explicit user approval.

### 4.2 Crash & Process Termination Recovery
Android/Termux can kill the backend with `SIGKILL` at any time:
- WAL mode guarantees committed transactions remain durable across hard crashes.
- On startup, a reconciliation step executes:
  - Marks any `terminal_sessions` with `status='active'` whose PID is dead/reused as `status='terminated_unexpectedly'`.
  - Marks any `job_runs` with `status='running'` as `status='interrupted'` and emits a recovery notification.
  - Deletes expired `pairing_codes`, `ws_tickets`, and `approval_requests`.

### 4.3 Log Rotation & Retention Policy
- Default retention (configurable in `config/app.default.toml`):
  - `command_audit_logs`: 90 days or max 20,000 rows
  - `notifications`: 30 days or max 5,000 rows
  - `device_metric_samples`: 24 hours
  - `backups`: Keep last 5 pre-migration/manual snapshots
- Periodic lightweight vacuum/prune task runs once daily while idle (never blocks user requests); uses `PRAGMA wal_checkpoint(TRUNCATE)` when DB exceeds threshold.

### 4.4 Android Room Cache Schema (Offline Mirror)
Stores read-only snapshots of:
- `cached_dashboard_summary` (1 row)
- `cached_projects` (mirrors `projects` metadata)
- `cached_git_repos` (mirrors `git_repos` status)
- `cached_notifications` (latest 100 alerts)
- `cached_ai_messages` (latest 50 turns, redacted)
Never stores: `GEMINI_API_KEY`, `GITHUB_TOKEN`, backend private keys, or unredacted terminal logs.
