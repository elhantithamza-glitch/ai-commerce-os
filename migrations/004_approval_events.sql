-- Append-only application audit trail for approval lifecycle events.
CREATE TABLE IF NOT EXISTS approval_events (
    event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    action_id TEXT NOT NULL REFERENCES action_approvals(action_id),
    owner_id TEXT NOT NULL,
    event_type TEXT NOT NULL
        CHECK (event_type IN ('proposed', 'approved', 'rejected', 'consumed')),
    actor_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS approval_events_owner_time_idx
    ON approval_events (owner_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS approval_events_action_time_idx
    ON approval_events (action_id, occurred_at DESC);
