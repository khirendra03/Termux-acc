-- Termux AI Command Center — Migration 0001: Initial v1.0 Schema
-- Engine: SQLite 3 (WAL mode, foreign_keys=ON)

CREATE TABLE IF NOT EXISTS paired_devices (
    id TEXT PRIMARY KEY,
    device_name TEXT NOT NULL,
    client_type TEXT NOT NULL CHECK (client_type IN ('android', 'web', 'cli')),
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS pairing_codes (
    id TEXT PRIMARY KEY,
    code_hash TEXT NOT NULL UNIQUE,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ws_tickets (
    ticket_hash TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES paired_devices(id) ON DELETE CASCADE,
    scope TEXT NOT NULL CHECK (scope IN ('events', 'terminal')),
    resource_id TEXT,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES paired_devices(id) ON DELETE CASCADE,
    operation_id TEXT NOT NULL,
    policy_tier TEXT NOT NULL CHECK (policy_tier IN ('controlled', 'restricted')),
    args_canonical_json TEXT NOT NULL,
    args_sha256 TEXT NOT NULL,
    canonical_preview TEXT NOT NULL,
    impact_summary TEXT NOT NULL,
    confirmation_phrase TEXT,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'consumed', 'expired', 'denied')),
    expires_at TEXT NOT NULL,
    approved_at TEXT,
    consumed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS command_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    device_id TEXT REFERENCES paired_devices(id) ON DELETE SET NULL,
    module TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    policy_tier TEXT NOT NULL CHECK (policy_tier IN ('read_only', 'controlled', 'restricted', 'interactive_pty')),
    args_redacted_json TEXT NOT NULL,
    approval_id TEXT,
    exit_code INTEGER,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('ok', 'error', 'denied', 'approval_required', 'timeout')),
    output_excerpt_redacted TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS terminal_sessions (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES paired_devices(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    cwd TEXT NOT NULL,
    cols INTEGER NOT NULL DEFAULT 80,
    rows INTEGER NOT NULL DEFAULT 24,
    pid INTEGER,
    status TEXT NOT NULL CHECK (status IN ('active', 'closed', 'terminated_unexpectedly')),
    created_at TEXT NOT NULL,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS command_templates (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    command_preview TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_path TEXT NOT NULL UNIQUE,
    template TEXT NOT NULL,
    python_version TEXT,
    venv_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS git_repos (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
    local_path TEXT NOT NULL UNIQUE,
    remote_url TEXT,
    default_branch TEXT NOT NULL DEFAULT 'main',
    github_owner_repo TEXT,
    last_synced_at TEXT
);

CREATE TABLE IF NOT EXISTS ai_conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    explanation TEXT NOT NULL,
    suggested_command_json TEXT,
    proposed_file_changes_json TEXT,
    execution_state TEXT NOT NULL DEFAULT 'not_executed' CHECK (execution_state = 'not_executed'),
    redactions_applied INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
    workflow_id TEXT,
    module TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed', 'cancelled', 'interrupted')),
    exit_code INTEGER,
    output_excerpt_redacted TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    level TEXT NOT NULL CHECK (level IN ('info', 'success', 'warning', 'error')),
    module TEXT NOT NULL,
    title TEXT NOT NULL,
    message_redacted TEXT NOT NULL,
    related_job_id TEXT,
    read_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_created_at ON command_audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_module_tier ON command_audit_logs(module, policy_tier);
CREATE INDEX IF NOT EXISTS idx_notifications_unread ON notifications(read_at, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_status_exp ON approval_requests(status, expires_at);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON job_runs(status, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_ai_messages_conv ON ai_messages(conversation_id, created_at ASC);
