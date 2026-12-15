-- Encrypted Shopify credentials scoped to the verified tenant/account binding.
-- Plaintext OAuth tokens and encryption keys must never be persisted in PostgreSQL.
CREATE TABLE IF NOT EXISTS shopify_account_credentials (
    account_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    shop_domain TEXT NOT NULL,
    encrypted_payload BYTEA NOT NULL,
    access_expires_at TIMESTAMPTZ NOT NULL,
    refresh_expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT shopify_credentials_domain_format
        CHECK (
            shop_domain = lower(btrim(shop_domain))
            AND shop_domain ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?\\.myshopify\\.com$'
        ),
    CONSTRAINT shopify_credentials_owner_account_fk
        FOREIGN KEY (owner_id, account_id)
        REFERENCES store_accounts (owner_id, id)
        ON DELETE CASCADE,
    CONSTRAINT shopify_credentials_binding_fk
        FOREIGN KEY (account_id)
        REFERENCES shopify_account_bindings (account_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS shopify_credentials_refresh_expiry_idx
    ON shopify_account_credentials (refresh_expires_at);
