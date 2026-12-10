import sqlite3

import pytest
from cryptography.fernet import Fernet

from app.integrations.etsy.token_store import EncryptedEtsyTokenStore, EtsyTokenStoreError


def bundle(access="access-secret", refresh="refresh-secret"):
    return {"access_token": access, "refresh_token": refresh, "expires_in": 3600,
            "scope": "listings_r transactions_r"}


def test_etsy_vault_encrypts_and_atomically_replaces_rotating_pair(tmp_path):
    db = tmp_path / "etsy.sqlite3"
    store = EncryptedEtsyTokenStore(db, Fernet.generate_key().decode())
    store.save(123456, bundle())
    with sqlite3.connect(db) as connection:
        ciphertext = connection.execute(
            "SELECT encrypted_payload FROM etsy_tokens WHERE shop_id=123456"
        ).fetchone()[0]
    assert b"access-secret" not in ciphertext
    assert b"refresh-secret" not in ciphertext
    rotated = bundle("access-new", "refresh-new")
    store.save(123456, rotated)
    assert store.get(123456) == rotated


def test_etsy_vault_wrong_key_and_invalid_records_fail_closed(tmp_path):
    db = tmp_path / "etsy.sqlite3"
    EncryptedEtsyTokenStore(db, Fernet.generate_key().decode()).save(123456, bundle())
    wrong = EncryptedEtsyTokenStore(db, Fernet.generate_key().decode())
    with pytest.raises(EtsyTokenStoreError, match="decrypted"):
        wrong.get(123456)
    with pytest.raises(ValueError, match="complete"):
        wrong.save(123456, {"access_token": "partial"})
    with pytest.raises(ValueError, match="shop ID"):
        wrong.save(0, bundle())


def test_etsy_vault_get_delete_and_missing(tmp_path):
    store = EncryptedEtsyTokenStore(tmp_path / "etsy.sqlite3", Fernet.generate_key().decode())
    assert store.get(123456) is None
    store.save(123456, bundle())
    assert store.delete(123456) is True
    assert store.delete(123456) is False
