import sqlite3

import pytest
from cryptography.fernet import Fernet

from app.integrations.shopify.token_store import (
    EncryptedShopifyTokenStore,
    ShopifyTokenStoreError,
)


def token_bundle(access="access-secret", refresh="refresh-secret"):
    return {
        "access_token": access,
        "expires_in": 3600,
        "refresh_token": refresh,
        "refresh_token_expires_in": 7776000,
        "scope": "read_products read_orders",
    }


def test_token_vault_encrypts_persists_and_rotates_tokens(tmp_path):
    db = tmp_path / "tokens.sqlite3"
    key = Fernet.generate_key().decode()
    store = EncryptedShopifyTokenStore(db, key)
    store.save("demo-store.myshopify.com", token_bundle())
    assert store.get("demo-store.myshopify.com") == token_bundle()

    with sqlite3.connect(db) as connection:
        stored = connection.execute(
            "SELECT encrypted_payload FROM shopify_tokens"
        ).fetchone()[0]
    assert b"access-secret" not in stored
    assert b"refresh-secret" not in stored

    rotated = token_bundle("new-access", "new-refresh")
    store.save("demo-store.myshopify.com", rotated)
    assert store.get("demo-store.myshopify.com") == rotated


def test_token_vault_wrong_key_and_validation_fail_closed(tmp_path):
    db = tmp_path / "tokens.sqlite3"
    key = Fernet.generate_key().decode()
    EncryptedShopifyTokenStore(db, key).save("demo-store.myshopify.com", token_bundle())
    wrong_key_store = EncryptedShopifyTokenStore(db, Fernet.generate_key().decode())
    with pytest.raises(ShopifyTokenStoreError, match="decrypted"):
        wrong_key_store.get("demo-store.myshopify.com")
    with pytest.raises(ValueError, match="complete"):
        wrong_key_store.save("demo-store.myshopify.com", {"access_token": "partial"})


def test_token_vault_get_delete_and_missing_record(tmp_path):
    store = EncryptedShopifyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    assert store.get("demo-store.myshopify.com") is None
    store.save("demo-store.myshopify.com", token_bundle())
    assert store.delete("demo-store.myshopify.com") is True
    assert store.delete("demo-store.myshopify.com") is False
