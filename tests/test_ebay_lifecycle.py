import sqlite3

import pytest
from cryptography.fernet import Fernet

from app.integrations.ebay.config import EbayConfig
from app.integrations.ebay.lifecycle import EbayTokenLifecycle
from app.integrations.ebay.oauth import EbayTokenClient, EbayOAuthError
from app.integrations.ebay.token_store import EncryptedEbayTokenStore


SCOPES = (
    "https://api.ebay.com/oauth/api_scope/sell.inventory.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.fulfillment.readonly",
)


def test_ebay_encrypted_token_lifecycle_and_refresh(tmp_path):
    calls = []
    def transport(url, data, headers, timeout):
        calls.append(data)
        if data["grant_type"] == "authorization_code":
            return {"access_token": "user-access", "refresh_token": "refresh-1",
                    "expires_in": 7200, "scope": " ".join(SCOPES)}
        return {"access_token": "user-access-2", "expires_in": 7200,
                "scope": " ".join(SCOPES)}

    config = EbayConfig("sandbox", "id", "secret", "Runame", SCOPES)
    client = EbayTokenClient(config, transport=transport)
    store = EncryptedEbayTokenStore(
        tmp_path / "ebay.sqlite3", Fernet.generate_key().decode()
    )
    lifecycle = EbayTokenLifecycle(client, store)
    result = lifecycle.complete_callback(
        {"state": "csrf", "code": "auth-code"}, "csrf", "seller-account"
    )
    assert result["connected"] is True
    assert "access_token" not in result
    assert store.get("seller-account")["refresh_token"] == "refresh-1"
    refreshed = lifecycle.refresh("seller-account")
    assert refreshed["connected"] is True
    assert store.get("seller-account")["access_token"] == "user-access-2"
    assert store.get("seller-account")["refresh_token"] == "refresh-1"
    assert calls[1]["refresh_token"] == "refresh-1"


def test_ebay_lifecycle_rejects_state_or_write_scopes_before_save(tmp_path):
    config = EbayConfig("sandbox", "id", "secret", "Runame", SCOPES)
    store = EncryptedEbayTokenStore(
        tmp_path / "ebay.sqlite3", Fernet.generate_key().decode()
    )
    client = EbayTokenClient(
        config,
        transport=lambda *args: {
            "access_token": "access", "refresh_token": "refresh",
            "expires_in": 3600,
            "scope": "https://api.ebay.com/oauth/api_scope/sell.fulfillment",
        },
    )
    lifecycle = EbayTokenLifecycle(client, store)
    with pytest.raises(EbayOAuthError, match="state"):
        lifecycle.complete_callback({"state": "bad", "code": "code"}, "good", "account")
    with pytest.raises(EbayOAuthError, match="unapproved"):
        lifecycle.complete_callback({"state": "good", "code": "code"}, "good", "account")
    assert store.get("account") is None


def test_ebay_token_vault_encrypts_payload(tmp_path):
    db = tmp_path / "ebay.sqlite3"
    store = EncryptedEbayTokenStore(db, Fernet.generate_key().decode())
    bundle = {"access_token": "access-secret", "refresh_token": "refresh-secret",
              "expires_in": 7200, "scope": " ".join(SCOPES)}
    store.save("account", bundle)
    with sqlite3.connect(db) as connection:
        encrypted = connection.execute(
            "SELECT encrypted_payload FROM ebay_tokens WHERE account_key='account'"
        ).fetchone()[0]
    assert b"access-secret" not in encrypted
    assert b"refresh-secret" not in encrypted
    assert store.get("account") == bundle
