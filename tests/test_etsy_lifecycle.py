import pytest
from cryptography.fernet import Fernet

from app.integrations.etsy.lifecycle import EtsyTokenLifecycle
from app.integrations.etsy.oauth import EtsyOAuthError, EtsyTokenClient
from app.integrations.etsy.token_store import EncryptedEtsyTokenStore


def tokens(access, refresh, scope="listings_r transactions_r"):
    return {"access_token": access, "refresh_token": refresh,
            "expires_in": 3600, "scope": scope}


def test_etsy_lifecycle_verifies_callback_and_rotates_pair_without_exposing_secrets(tmp_path):
    calls = []
    def transport(url, data, timeout):
        calls.append(data)
        if data["grant_type"] == "authorization_code":
            return tokens("123.user-access", "user-refresh-1")
        return tokens("123.user-access-2", "user-refresh-2")

    store = EncryptedEtsyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    lifecycle = EtsyTokenLifecycle(EtsyTokenClient("client-id", transport=transport), store)
    status = lifecycle.complete_callback(
        {"state": "csrf", "code": "auth-code"}, "csrf", "v" * 43,
        "https://app.example.com/etsy/callback", 123,
    )
    assert status == {"shop_id": 123, "scope": "listings_r transactions_r",
                      "expires_in": 3600, "connected": True}
    assert "access_token" not in status
    assert store.get(123) == tokens("123.user-access", "user-refresh-1")
    refreshed = lifecycle.refresh(123)
    assert refreshed["connected"] is True
    assert calls[1]["refresh_token"] == "user-refresh-1"
    assert store.get(123) == tokens("123.user-access-2", "user-refresh-2")


def test_etsy_lifecycle_rejects_bad_state_and_write_scopes_before_save(tmp_path):
    store = EncryptedEtsyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    bad_scope = tokens("access", "refresh", "listings_r transactions_r listings_w")
    client = EtsyTokenClient("client-id", transport=lambda *args: bad_scope)
    lifecycle = EtsyTokenLifecycle(client, store)
    with pytest.raises(EtsyOAuthError, match="state"):
        lifecycle.complete_callback({"state": "wrong", "code": "code"}, "right",
                                    "v" * 43, "https://app.example.com/callback", 123)
    with pytest.raises(EtsyOAuthError, match="read-only"):
        lifecycle.complete_callback({"state": "right", "code": "code"}, "right",
                                    "v" * 43, "https://app.example.com/callback", 123)
    assert store.get(123) is None


def test_etsy_lifecycle_requires_existing_tokens_for_refresh(tmp_path):
    store = EncryptedEtsyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    lifecycle = EtsyTokenLifecycle(
        EtsyTokenClient("client-id", transport=lambda *args: {}),
        store,
    )
    with pytest.raises(LookupError, match="No Etsy token pair"):
        lifecycle.refresh(123)
