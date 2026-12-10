import sqlite3

import pytest
from cryptography.fernet import Fernet

from app.integrations.gumroad.token_store import (
    EncryptedGumroadTokenStore,
    GumroadTokenStoreError,
)


def test_gumroad_token_is_encrypted_and_replaceable(tmp_path):
    db = tmp_path / "gumroad.sqlite3"
    store = EncryptedGumroadTokenStore(db, Fernet.generate_key().decode())
    store.save("seller-1", "secret-token")
    with sqlite3.connect(db) as connection:
        encrypted = connection.execute(
            "SELECT encrypted_token FROM gumroad_tokens WHERE account_key='seller-1'"
        ).fetchone()[0]
    assert b"secret-token" not in encrypted
    assert store.get("seller-1") == "secret-token"
    store.save("seller-1", "rotated-token")
    assert store.get("seller-1") == "rotated-token"


def test_gumroad_token_wrong_key_and_empty_values_fail_closed(tmp_path):
    db = tmp_path / "gumroad.sqlite3"
    EncryptedGumroadTokenStore(db, Fernet.generate_key().decode()).save("seller-1", "secret")
    wrong = EncryptedGumroadTokenStore(db, Fernet.generate_key().decode())
    with pytest.raises(GumroadTokenStoreError, match="decrypted"):
        wrong.get("seller-1")
    with pytest.raises(ValueError, match="account key"):
        wrong.save("", "token")
    with pytest.raises(ValueError, match="access token"):
        wrong.save("seller-1", "")


def test_gumroad_token_get_delete_and_missing(tmp_path):
    store = EncryptedGumroadTokenStore(tmp_path / "gumroad.sqlite3", Fernet.generate_key().decode())
    assert store.get("seller-1") is None
    store.save("seller-1", "secret")
    assert store.delete("seller-1") is True
    assert store.delete("seller-1") is False
