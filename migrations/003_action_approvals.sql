-- Durable, owner-scoped approvals. Approval is bound to an immutable payload digest.
CREATE TABLE IF NOT EXISTS action_approvals (
    action_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    payload_sha256 TEXT NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    status TEXT NOT NULL DEFAULT 'proposed'
        CHECK (status IN ('proposed', 'approved', 'rejected', 'consumed', 'expired')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    decided_at TIMESTAMPTZ,
    decided_by TEXT,
    consumed_at TIMESTAMPTZ,
    CHECK (expires_at > created_at),
    CHECK (
        (status IN ('proposed', 'expired') AND decided_at IS NULL AND decided_by IS NULL)
        OR
        (status IN ('approved', 'rejected', 'consumed')
            AND decided_at IS NOT NULL AND decided_by IS NOT NULL)
    ),
    CHECK ((status = 'consumed' AND consumed_at IS NOT NULL)
        OR (status <> 'consumed' AND consumed_at IS NULL))
);
CREATE INDEX IF NOT EXISTS action_approvals_owner_status_idx
    ON action_approvals (owner_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS action_approvals_expiry_idx
    ON action_approvals (expires_at) WHERE status IN ('proposed', 'approved');
