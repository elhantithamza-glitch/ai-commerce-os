import pytest
from cryptography.fernet import Fernet

from app.integrations.shopify.lifecycle import ShopifyTokenLifecycle
from app.integrations.shopify.oauth import ShopifyTokenClient
from app.integrations.shopify.token_store import EncryptedShopifyTokenStore


def response(access, refresh):
    return {
        "access_token": access,
        "expires_in": 3600,
        "refresh_token": refresh,
        "refresh_token_expires_in": 7776000,
        "scope": "read_products read_orders",
    }


def test_lifecycle_installs_and_rotates_token_pair_without_returning_secrets(tmp_path):
    calls = []

    def transport(url, data, timeout):
        calls.append(data)
        if "code" in data:
            return response("access-1", "refresh-1")
        return response("access-2", "refresh-2")

    store = EncryptedShopifyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    lifecycle = ShopifyTokenLifecycle(
        ShopifyTokenClient("client-id", "client-secret", transport=transport), store
    )
    installed = lifecycle.install("demo-store.myshopify.com", "auth-code")
    assert installed["scope"] == "read_products read_orders"
    assert "access_token" not in installed
    assert store.get("demo-store.myshopify.com") == response("access-1", "refresh-1")

    rotated = lifecycle.refresh("demo-store.myshopify.com")
    assert rotated["expires_in"] == 3600
    assert "refresh_token" not in rotated
    assert calls[1]["refresh_token"] == "refresh-1"
    assert store.get("demo-store.myshopify.com") == response("access-2", "refresh-2")


def test_lifecycle_requires_existing_token_before_refresh(tmp_path):
    store = EncryptedShopifyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    client = ShopifyTokenClient("client-id", "client-secret", transport=lambda *args: {})
    lifecycle = ShopifyTokenLifecycle(client, store)
    with pytest.raises(LookupError, match="No Shopify token pair"):
        lifecycle.refresh("demo-store.myshopify.com")


def signed_callback(secret, state="csrf-state"):
    import hashlib
    import hmac

    query = {
        "code": "auth-code",
        "shop": "demo-store.myshopify.com",
        "state": state,
    }
    message = "&".join(f"{key}={value}" for key, value in sorted(query.items()))
    query["hmac"] = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    return query


def test_verified_callback_checks_state_and_scopes_before_persisting(tmp_path):
    store = EncryptedShopifyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    client = ShopifyTokenClient(
        "client-id", "client-secret",
        transport=lambda *args: response("access-callback", "refresh-callback"),
    )
    lifecycle = ShopifyTokenLifecycle(client, store)
    status = lifecycle.complete_callback(
        signed_callback("client-secret"), "client-secret", "csrf-state"
    )
    assert status["shop"] == "demo-store.myshopify.com"
    assert store.get(status["shop"]) == response("access-callback", "refresh-callback")
    assert "access_token" not in status

    with pytest.raises(Exception, match="state validation"):
        lifecycle.complete_callback(
            signed_callback("client-secret", "wrong-state"), "client-secret", "csrf-state"
        )


def test_callback_rejects_extra_or_write_scopes_before_persisting(tmp_path):
    store = EncryptedShopifyTokenStore(tmp_path / "tokens.sqlite3", Fernet.generate_key().decode())
    client = ShopifyTokenClient(
        "client-id", "client-secret",
        transport=lambda *args: {
            **response("access-write", "refresh-write"),
            "scope": "read_products read_orders write_products",
        },
    )
    lifecycle = ShopifyTokenLifecycle(client, store)
    with pytest.raises(Exception, match="approved read-only"):
        lifecycle.complete_callback(
            signed_callback("client-secret"), "client-secret", "csrf-state"
        )
    assert store.get("demo-store.myshopify.com") is None
