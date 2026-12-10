import base64
import json
from urllib.parse import parse_qs

import pytest

from app.integrations.ebay.config import EbayConfig
from app.integrations.ebay.token import (
    exchange_authorization_code,
    refresh_user_access_token,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def configured():
    return EbayConfig(
        "sandbox",
        "client-id",
        "client-secret",
        "test-runame",
        ("scope.one", "scope.two"),
    )


def test_exchange_authorization_code_builds_expected_request(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = request.headers
        captured["form"] = parse_qs(request.data.decode())
        captured["timeout"] = timeout
        return FakeResponse({"access_token": "access", "refresh_token": "refresh"})

    monkeypatch.setattr("app.integrations.ebay.token.urlopen", fake_urlopen)
    result = exchange_authorization_code(configured(), "one-time-code")

    assert captured["url"] == "https://api.sandbox.ebay.com/identity/v1/oauth2/token"
    assert captured["form"] == {
        "grant_type": ["authorization_code"],
        "code": ["one-time-code"],
        "redirect_uri": ["test-runame"],
    }
    expected = base64.b64encode(b"client-id:client-secret").decode()
    assert captured["headers"]["Authorization"] == f"Basic {expected}"
    assert result["refresh_token"] == "refresh"


def test_refresh_token_uses_production_endpoint_and_scopes(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["form"] = parse_qs(request.data.decode())
        return FakeResponse({"access_token": "new-access"})

    config = EbayConfig(
        "production", "client-id", "client-secret", "runame", ("scope.a", "scope.b")
    )
    monkeypatch.setattr("app.integrations.ebay.token.urlopen", fake_urlopen)
    result = refresh_user_access_token(config, "refresh-secret")

    assert captured["url"] == "https://api.ebay.com/identity/v1/oauth2/token"
    assert captured["form"]["grant_type"] == ["refresh_token"]
    assert captured["form"]["refresh_token"] == ["refresh-secret"]
    assert captured["form"]["scope"] == ["scope.a scope.b"]
    assert result["access_token"] == "new-access"


def test_token_helpers_reject_missing_inputs():
    with pytest.raises(ValueError):
        exchange_authorization_code(configured(), "")
    with pytest.raises(ValueError):
        refresh_user_access_token(configured(), "")


def test_token_helper_fails_closed_when_unconfigured():
    config = EbayConfig("sandbox", None, None, None, ())
    with pytest.raises(RuntimeError):
        exchange_authorization_code(config, "code")
