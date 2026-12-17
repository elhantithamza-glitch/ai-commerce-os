import hashlib
import hmac

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.connectors.registry import ConnectorRegistry
from app.integrations.shopify.oauth import ShopifyOAuthError
from app.services.shopify_oauth_callback import (
    ShopifyOAuthConnectionResult,
    complete_shopify_callback_from_state,
)


SECRET = "shopify-test-client-secret"


def signed_query(**values):
    message = "&".join(f"{key}={value}" for key, value in sorted(values.items()))
    values["hmac"] = hmac.new(SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
    return values


class Resolver:
    def __init__(self, identity=("tenant-1", "account-1")):
        self.identity = identity
        self.calls = 0

    def resolve_identity(self, *, shop_domain, state):
        self.calls += 1
        assert shop_domain == "demo-shop.myshopify.com"
        assert state == "x" * 43
        return self.identity


class CallbackService:
    _client_secret = SECRET

    def __init__(self):
        self.completed = None

    def complete(self, *, owner_id, account_id, query):
        self.completed = (owner_id, account_id, query["shop"])
        return ShopifyOAuthConnectionResult(
            owner_id=owner_id,
            account_id=account_id,
            shop_domain=query["shop"],
            granted_scopes=frozenset({"read_products", "read_orders"}),
            verification_status="verified",
        )


def test_signed_callback_resolves_tenant_and_completes_once():
    query = signed_query(
        code="temporary-code",
        shop="demo-shop.myshopify.com",
        state="x" * 43,
        timestamp="1790000000",
    )
    resolver = Resolver()
    service = CallbackService()

    result = complete_shopify_callback_from_state(service, resolver, query=query)

    assert resolver.calls == 1
    assert service.completed == ("tenant-1", "account-1", "demo-shop.myshopify.com")
    assert result.verification_status == "verified"


def test_invalid_hmac_is_rejected_before_state_lookup():
    query = {
        "code": "temporary-code",
        "shop": "demo-shop.myshopify.com",
        "state": "x" * 43,
        "timestamp": "1790000000",
        "hmac": "0" * 64,
    }
    resolver = Resolver()

    with pytest.raises(ShopifyOAuthError):
        complete_shopify_callback_from_state(CallbackService(), resolver, query=query)

    assert resolver.calls == 0


def test_callback_endpoint_fails_closed_when_oauth_not_configured(monkeypatch):
    monkeypatch.delenv("AI_COMMERCE_API_TOKEN", raising=False)
    client = TestClient(create_app(ConnectorRegistry()))
    response = client.get("/v1/oauth/shopify/callback")
    assert response.status_code == 503


def test_callback_endpoint_returns_only_connection_metadata():
    query = signed_query(
        code="temporary-code",
        shop="demo-shop.myshopify.com",
        state="x" * 43,
        timestamp="1790000000",
    )
    service = CallbackService()
    resolver = Resolver()
    client = TestClient(create_app(
        ConnectorRegistry(),
        shopify_oauth_callback=service,
        shopify_oauth_state_resolver=resolver,
    ))

    response = client.get("/v1/oauth/shopify/callback", params=query)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": "connected",
        "account_id": "account-1",
        "shop_domain": "demo-shop.myshopify.com",
        "granted_scopes": ["read_orders", "read_products"],
        "verification_status": "verified",
    }
    assert "temporary-code" not in response.text
