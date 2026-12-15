-- Bind a Shopify shop to exactly one owner-scoped commerce account.
-- This table stores identity/verification metadata only; OAuth credentials remain elsewhere.
ALTER TABLE store_accounts
    ADD CONSTRAINT store_accounts_owner_id_id_key UNIQUE (owner_id, id);

CREATE TABLE IF NOT EXISTS shopify_account_bindings (
    account_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    shop_domain TEXT NOT NULL UNIQUE,
    verification_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (verification_status IN ('pending', 'verified')),
    verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT shopify_binding_domain_format
        CHECK (
            shop_domain = lower(btrim(shop_domain))
            AND shop_domain ~ '^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.myshopify\.compending' AND verified_at IS NULL)
            OR (verification_status = 'verified' AND verified_at IS NOT NULL)
        ),
    CONSTRAINT shopify_binding_account_owner_fk
        FOREIGN KEY (owner_id, account_id)
        REFERENCES store_accounts (owner_id, id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS shopify_account_bindings_owner_idx
    ON shopify_account_bindings (owner_id, account_id);

        ),
    CONSTRAINT shopify_binding_verification_timestamp
        CHECK (
            (verification_status = 'pending' AND verified_at IS NULL)
            OR (verification_status = 'verified' AND verified_at IS NOT NULL)
        ),
    CONSTRAINT shopify_binding_account_owner_fk
        FOREIGN KEY (owner_id, account_id)
        REFERENCES store_accounts (owner_id, id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS shopify_account_bindings_owner_idx
    ON shopify_account_bindings (owner_id, account_id);
pending' AND verified_at IS NULL)
            OR (verification_status = 'verified' AND verified_at IS NOT NULL)
        ),
    CONSTRAINT shopify_binding_account_owner_fk
        FOREIGN KEY (owner_id, account_id)
        REFERENCES store_accounts (owner_id, id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS shopify_account_bindings_owner_idx
    ON shopify_account_bindings (owner_id, account_id);

        ),
    CONSTRAINT shopify_binding_verification_timestamp
        CHECK (
            (verification_status = 'pending' AND verified_at IS NULL)
            OR (verification_status = 'verified' AND verified_at IS NOT NULL)
        ),
    CONSTRAINT shopify_binding_account_owner_fk
        FOREIGN KEY (owner_id, account_id)
        REFERENCES store_accounts (owner_id, id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS shopify_account_bindings_owner_idx
    ON shopify_account_bindings (owner_id, account_id);
