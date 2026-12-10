-- Initial PostgreSQL schema for multi-store read-only synchronization.
-- OAuth tokens are deliberately NOT stored in these tables.
CREATE TABLE IF NOT EXISTS store_accounts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    platform TEXT NOT NULL CHECK (platform IN ('shopify', 'etsy', 'gumroad', 'ebay')),
    external_account_id TEXT NOT NULL,
    display_name TEXT,
    connection_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (connection_status IN ('pending', 'connected', 'disabled', 'error')),
    granted_scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
    credential_ref TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (owner_id, platform, external_account_id)
);

CREATE TABLE IF NOT EXISTS commerce_records (
    id BIGSERIAL PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES store_accounts(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    record_type TEXT NOT NULL CHECK (record_type IN ('product', 'order', 'sale')),
    external_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    source_updated_at TIMESTAMPTZ,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (account_id, record_type, external_id)
);
CREATE INDEX IF NOT EXISTS commerce_records_account_type_idx
    ON commerce_records (account_id, record_type, synced_at DESC);

CREATE TABLE IF NOT EXISTS sync_runs (
    id BIGSERIAL PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES store_accounts(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    record_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    fetched_count INTEGER NOT NULL DEFAULT 0 CHECK (fetched_count >= 0),
    stored_count INTEGER NOT NULL DEFAULT 0 CHECK (stored_count >= 0),
    error_code TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS sync_runs_account_started_idx
    ON sync_runs (account_id, started_at DESC);
