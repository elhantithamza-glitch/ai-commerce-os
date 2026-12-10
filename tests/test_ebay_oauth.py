from urllib.parse import parse_qs, urlparse

import pytest

from app.integrations.ebay.config import EBAY_READ_SCOPES, EbayConfig
from app.integrations.ebay.oauth import (
    EbayOAuthError,
    EbayTokenClient,
    build_authorization_url,
    create_oauth_state,
    verify_callback_state,
    verify_oauth_state,
)

SECRET = "local-test-secret-that-is-at-least-32-characters"
SCOPES = (
    "https://api.ebay.com/oauth/api_scope/sell.inventory.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.fulfillment.readonly",
)


def config(environment="sandbox"):
    return EbayConfig(environment, "client-id", "client-secret", "MyRuName", SCOPES)


def test_signed_state_round_trip_and_expiry():
    state = create_oauth_state(SECRET, now=1000)
    assert verify_oauth_state(state, SECRET, now=1100)
    assert not verify_oauth_state(state, SECRET, now=1700)
    assert not verify_oauth_state(state + "x", SECRET, now=1100)


def test_state_rejects_future_and_short_secret():
    state = create_oauth_state(SECRET, now=2000)
    assert not verify_oauth_state(state, SECRET, now=1999)
    with pytest.raises(ValueError):
        create_oauth_state("short")


def test_authorization_url_uses_sandbox_and_encoded_read_only_scopes():
    url = build_authorization_url(config(), "signed-state")
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "auth.sandbox.ebay.com"
    assert params["client_id"] == ["client-id"]
    assert params["redirect_uri"] == ["MyRuName"]
    assert set(params["scope"][0].split()) == set(SCOPES)
    assert params["state"] == ["signed-state"]


def test_authorization_url_production_and_callback_state():
    url = build_authorization_url(config("production"), "signed-state")
    assert url.startswith("https://auth.ebay.com/oauth2/authorize?")
    assert verify_callback_state({"state": "csrf", "code": "auth-code"}, "csrf") == "auth-code"
    with pytest.raises(EbayOAuthError, match="state"):
        verify_callback_state({"state": "bad", "code": "code"}, "csrf")
    with pytest.raises(EbayOAuthError, match="denied"):
        verify_callback_state({"state": "csrf", "error": "access_denied"}, "csrf")


def test_authorization_url_fails_closed_when_unconfigured_or_write_scope():
    with pytest.raises(EbayOAuthError, match="incomplete"):
        build_authorization_url(EbayConfig("sandbox", None, None, None, ()), "state")
    bad = EbayConfig("sandbox", "id", "secret", "Runame",
                     ("https://api.ebay.com/oauth/api_scope/sell.fulfillment",))
    with pytest.raises(EbayOAuthError, match="read-only"):
        build_authorization_url(bad, "state")


def test_token_exchange_uses_basic_auth_and_ru_name_redirect():
    calls = []
    def transport(url, data, headers, timeout):
        calls.append((url, data, headers, timeout))
        return {"access_token": "user-access", "expires_in": 7200,
                "token_type": "User Access Token", "scope": " ".join(SCOPES)}
    client = EbayTokenClient(config(), transport=transport)
    result = client.exchange_code("authorization-code")
    assert result["access_token"] == "user-access"
    url, data, headers, _ = calls[0]
    assert url == "https://api.sandbox.ebay.com/identity/v1/oauth2/token"
    assert data["grant_type"] == "authorization_code"
    assert data["redirect_uri"] == "MyRuName"
    assert headers["Authorization"].startswith("Basic ")
    assert "client-secret" not in headers["Authorization"]


def test_refresh_uses_approved_scopes_and_rejects_write_scope():
    calls = []
    def transport(url, data, headers, timeout):
        calls.append(data)
        return {"access_token": "new-access", "expires_in": 7200,
                "token_type": "User Access Token", "scope": " ".join(SCOPES)}
    client = EbayTokenClient(config(), transport=transport)
    assert client.refresh("refresh-secret")["access_token"] == "new-access"
    assert calls[0]["grant_type"] == "refresh_token"
    assert calls[0]["refresh_token"] == "refresh-secret"
    assert set(calls[0]["scope"].split()).issubset(EBAY_READ_SCOPES)

    bad = EbayTokenClient(
        config(),
        transport=lambda *args: {
            "access_token": "access", "expires_in": 3600,
            "scope": "https://api.ebay.com/oauth/api_scope/sell.fulfillment",
        },
    )
    with pytest.raises(EbayOAuthError, match="unapproved"):
        bad.exchange_code("code")


def test_token_client_rejects_malformed_token_response():
    client = EbayTokenClient(config(), transport=lambda *args: {"access_token": "x"})
    with pytest.raises(EbayOAuthError, match="expiry"):
        client.exchange_code("code")
