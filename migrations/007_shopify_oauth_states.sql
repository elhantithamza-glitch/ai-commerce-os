-- Short-lived, one-time Shopify OAuth state. Only SHA-256 digests are persisted.
CREATE TABLE IF NOT EXISTS shopify_oauth_states (
    state_hash CHAR(64) PRIMARY KEY,
    owner_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    shop_domain TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT shopify_oauth_state_hash_format
        CHECK (state_hash ~ '^[a-f0-9]{64}$'),
    CONSTRAINT shopify_oauth_state_domain_format
        CHECK (
            shop_domain = lower(btrim(shop_domain))
            AND shop_domain ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?\.myshopify\.com$'
        ),
    CONSTRAINT shopify_oauth_state_owner_account_fk
        FOREIGN KEY (owner_id, account_id)
        REFERENCES store_accounts (owner_id, id)
        ON DELETE CASCADE,
    CONSTRAINT shopify_oauth_state_binding_fk
        FOREIGN KEY (account_id)
        REFERENCES shopify_account_bindings (account_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS shopify_oauth_states_expiry_idx
    ON shopify_oauth_states (expires_at)
    WHERE consumed_at IS NULL;
