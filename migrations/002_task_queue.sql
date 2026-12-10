-- PostgreSQL durable task queue. Payloads must never contain credentials or payment secrets.
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    task_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 20),
    available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_until TIMESTAMPTZ,
    lease_token TEXT,
    result JSONB,
    last_error TEXT,
    CHECK (
        (status = 'running' AND lease_token IS NOT NULL AND locked_until IS NOT NULL)
        OR
        (status <> 'running' AND lease_token IS NULL AND locked_until IS NULL)
    )
);
CREATE INDEX IF NOT EXISTS jobs_ready_idx
    ON jobs (available_at, created_at) WHERE status = 'queued';
CREATE INDEX IF NOT EXISTS jobs_expired_lease_idx
    ON jobs (locked_until, available_at) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS jobs_user_status_idx
    ON jobs (user_id, status, created_at DESC);
