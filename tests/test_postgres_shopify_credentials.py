import hashlib
import json

import pytest
from cryptography.fernet import Fernet

from app.services.postgres_shopify_credentials import (
    PostgresShopifyCredentialStore,
    ShopifyCredentialStoreError,
)


class FakeCursor:
    def __init__(self, row=None):
        self.row = row
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params):
        self.calls.append((query, params))

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return self._cursor


def token_bundle(**overrides):
    result = {
        "access_token": "access-secret",
        "expires_in": 3600,
        "refresh_token": "refresh-secret",
        "refresh_token_expires_in": 7776000,
        "scope": "read_products read_orders",
    }
    result.update(overrides)
    return result


def test_postgres_vault_encrypts_and_scopes_save_to_pending_owner_account_after_state_consumption():
    cursor = FakeCursor(("account-a",))
    store = PostgresShopifyCredentialStore(
        lambda: FakeConnection(cursor), Fernet.generate_key().decode()
    )
    store.save_for_account(
        owner_id="tenant-a", account_id="account-a",
        shop_domain="shop-a.myshopify.com", token_bundle=token_bundle(), oauth_state="a" * 48,
    )
    query, params = cursor.calls[0]
    assert "verification_status = 'pending'" in query
    assert "s.consumed_at IS NOT NULL" in query
    assert "s.expires_at > NOW()" in query
    assert "b.owner_id = %s" in query and "b.account_id = %s" in query
    assert b"access-secret" not in params[0]
    assert b"refresh-secret" not in params[0]
    assert params[1:] == (
        3600, 7776000, "tenant-a", "account-a", "shop-a.myshopify.com",
        hashlib.sha256(("a" * 48).encode()).hexdigest(),
    )


def test_postgres_vault_refuses_to_save_without_verified_binding():
    cursor = FakeCursor(None)
    store = PostgresShopifyCredentialStore(
        lambda: FakeConnection(cursor), Fernet.generate_key().decode()
    )
    with pytest.raises(LookupError, match="Consumed OAuth state"):
        store.save_for_account(
            owner_id="tenant-a", account_id="account-a",
            shop_domain="shop-a.myshopify.com", token_bundle=token_bundle(), oauth_state="b" * 48,
        )


def test_postgres_vault_decrypts_only_exact_owner_account_shop_tuple():
    key = Fernet.generate_key().decode()
    encrypted = Fernet(key.encode()).encrypt(
        json.dumps(token_bundle()).encode()
    )
    cursor = FakeCursor((encrypted,))
    store = PostgresShopifyCredentialStore(lambda: FakeConnection(cursor), key)
    result = store.get_for_account(
        owner_id="tenant-a", account_id="account-a", shop_domain="shop-a.myshopify.com"
    )
    assert result == token_bundle()
    query, params = cursor.calls[0]
    assert "c.owner_id = %s" in query
    assert "c.account_id = %s" in query
    assert "c.shop_domain = %s" in query
    assert "b.verification_status = 'verified'" in query
    assert params == ("tenant-a", "account-a", "shop-a.myshopify.com")


def test_postgres_vault_returns_none_for_other_tenant_or_missing_credentials():
    cursor = FakeCursor(None)
    store = PostgresShopifyCredentialStore(
        lambda: FakeConnection(cursor), Fernet.generate_key().decode()
    )
    assert store.get_for_account(
        owner_id="tenant-b", account_id="account-a", shop_domain="shop-a.myshopify.com"
    ) is None


def test_postgres_vault_rejects_invalid_bundle_and_domain():
    store = PostgresShopifyCredentialStore(
        lambda: FakeConnection(FakeCursor()), Fernet.generate_key().decode()
    )
    with pytest.raises(ValueError, match="complete"):
        store.save_for_account(
            owner_id="tenant-a", account_id="account-a",
            shop_domain="shop-a.myshopify.com", token_bundle={"access_token": "partial"}, oauth_state="c" * 48,
        )
    with pytest.raises(ValueError, match="required"):
        store.save_for_account(
            owner_id="tenant-a", account_id="account-a",
            shop_domain="bad.example.com", token_bundle=token_bundle(), oauth_state="c" * 48,
        )


def test_postgres_vault_rejects_decryption_with_wrong_key():
    stored_key = Fernet.generate_key().decode()
    wrong_key = Fernet.generate_key().decode()
    encrypted = Fernet(stored_key.encode()).encrypt(
        json.dumps(token_bundle()).encode()
    )
    store = PostgresShopifyCredentialStore(
        lambda: FakeConnection(FakeCursor((encrypted,))), wrong_key
    )
    with pytest.raises(ShopifyCredentialStoreError, match="could not be decrypted"):
        store.get_for_account(
            owner_id="tenant-a", account_id="account-a", shop_domain="shop-a.myshopify.com"
        )
