from urllib.parse import parse_qs, urlparse

import pytest

from app.integrations.etsy.oauth import (
    EtsyOAuthError,
    EtsyTokenClient,
    build_authorization_url,
    new_oauth_state,
    new_pkce_pair,
    verify_callback_state,
)


def test_pkce_verifier_and_challenge_are_valid_s256_pair():
    import base64
    import hashlib

    verifier, challenge = new_pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    assert challenge == expected


def test_authorization_url_uses_pkce_and_only_read_scopes():
    verifier, challenge = new_pkce_pair()
    state = new_oauth_state()
    url = build_authorization_url(
        "etsy-key", "https://app.example.com/etsy/callback", state, challenge
    )
    params = parse_qs(urlparse(url).query)
    assert params["response_type"] == ["code"]
    assert params["scope"] == ["listings_r transactions_r"]
    assert params["code_challenge"] == [challenge]
    assert params["code_challenge_method"] == ["S256"]
    assert verify_callback_state({"state": state, "code": "auth-code"}, state) == "auth-code"
    assert verifier


def test_authorization_rejects_write_scopes_and_non_https_redirects():
    with pytest.raises(EtsyOAuthError, match="read-only"):
        build_authorization_url(
            "etsy-key", "https://app.example.com/callback", "state", "challenge",
            ("listings_w",),
        )
    with pytest.raises(EtsyOAuthError, match="HTTPS"):
        build_authorization_url(
            "etsy-key", "http://app.example.com/callback", "state", "challenge"
        )


def test_token_exchange_and_refresh_use_pkce_and_rotate_token_pair():
    calls = []

    def transport(url, data, timeout):
        calls.append((url, data))
        return {
            "access_token": "12345.access",
            "refresh_token": "12345.refresh-new",
            "expires_in": 3600,
            "scope": "listings_r transactions_r",
        }

    client = EtsyTokenClient("etsy-key", transport=transport)
    exchanged = client.exchange_code(
        "auth-code", "a" * 43, "https://app.example.com/etsy/callback"
    )
    assert exchanged["access_token"] == "12345.access"
    assert calls[0][1]["grant_type"] == "authorization_code"
    assert calls[0][1]["code_verifier"] == "a" * 43
    refreshed = client.refresh("12345.refresh-old")
    assert refreshed["refresh_token"] == "12345.refresh-new"
    assert calls[1][1]["grant_type"] == "refresh_token"
    assert calls[1][1]["refresh_token"] == "12345.refresh-old"


def test_callback_state_and_token_response_validation_fail_closed():
    with pytest.raises(EtsyOAuthError, match="state"):
        verify_callback_state({"state": "wrong", "code": "code"}, "expected")
    with pytest.raises(EtsyOAuthError, match="authorization code"):
        verify_callback_state({"state": "expected"}, "expected")
    client = EtsyTokenClient("etsy-key", transport=lambda *args: {"access_token": "only"})
    with pytest.raises(EtsyOAuthError, match="missing required"):
        client.refresh("refresh-token")


def test_token_client_rejects_write_scopes_even_if_returned_by_provider():
    client = EtsyTokenClient(
        "etsy-key",
        transport=lambda *args: {
            "access_token": "12345.access",
            "refresh_token": "12345.refresh",
            "expires_in": 3600,
            "scope": "listings_r listings_w",
        },
    )
    with pytest.raises(EtsyOAuthError, match="read-only"):
        client.refresh("12345.refresh")
