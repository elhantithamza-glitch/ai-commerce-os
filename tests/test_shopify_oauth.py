import hashlib
import hmac

import pytest

from app.integrations.shopify.oauth import (
    ShopifyOAuthError,
    ShopifyTokenClient,
    new_oauth_state,
    verify_oauth_callback,
)


def signed_query(secret, state):
    query = {"code": "auth-code", "shop": "demo-store.myshopify.com", "state": state, "timestamp": "123"}
    message = "&".join(f"{key}={value}" for key, value in sorted(query.items()))
    query["hmac"] = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    return query


def test_oauth_state_and_callback_hmac_validation():
    state = new_oauth_state()
    assert len(state) >= 32
    query = signed_query("app-secret", state)
    assert verify_oauth_callback(query, "app-secret", state) == "demo-store.myshopify.com"
    with pytest.raises(ShopifyOAuthError, match="state"):
        verify_oauth_callback(query, "app-secret", "wrong-state")
    query["code"] = "tampered"
    with pytest.raises(ShopifyOAuthError, match="signature"):
        verify_oauth_callback(query, "app-secret", state)


def test_token_exchange_requests_expiring_offline_token_and_refresh():
    calls = []

    def transport(url, data, timeout):
        calls.append((url, data, timeout))
        return {
            "access_token": "shpat-access", "expires_in": 3600,
            "refresh_token": "shp-refresh", "refresh_token_expires_in": 7776000,
            "scope": "read_products read_orders",
        }

    client = ShopifyTokenClient("client-id", "client-secret", transport=transport)
    token = client.exchange_code("demo-store.myshopify.com", "code")
    assert calls[0][1]["expiring"] == "1"
    assert token["expires_in"] == 3600
    client.refresh("demo-store.myshopify.com", token["refresh_token"])
    assert calls[1][1]["grant_type"] == "refresh_token"


def test_oauth_rejects_invalid_shop_and_incomplete_token_response():
    client = ShopifyTokenClient("id", "secret", transport=lambda *args: {"access_token": "x"})
    with pytest.raises(ShopifyOAuthError, match="domain"):
        client.exchange_code("evil.example", "code")
    with pytest.raises(ShopifyOAuthError, match="expiring"):
        client.exchange_code("demo-store.myshopify.com", "code")
