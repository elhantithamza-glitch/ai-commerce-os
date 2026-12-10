from urllib.parse import parse_qs, urlparse

import pytest

from app.integrations.ebay.config import EbayConfig
from app.integrations.ebay.oauth import (
    build_authorization_url,
    create_oauth_state,
    verify_oauth_state,
)

SECRET = "local-test-secret-that-is-at-least-32-characters"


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


def test_authorization_url_uses_sandbox_and_encoded_scope():
    config = EbayConfig("sandbox", "client-id", "client-secret",
                        "https://example.test/callback", ("scope.one", "scope.two"))
    url = build_authorization_url(config, "signed-state")
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "auth.sandbox.ebay.com"
    assert params["client_id"] == ["client-id"]
    assert params["scope"] == ["scope.one scope.two"]
    assert params["state"] == ["signed-state"]


def test_authorization_url_fails_closed_when_unconfigured():
    config = EbayConfig("sandbox", None, None, None, ())
    with pytest.raises(RuntimeError):
        build_authorization_url(config, "state")
