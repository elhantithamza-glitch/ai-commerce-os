"""Etsy OAuth 2.0 Authorization Code + PKCE helpers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

TOKEN_URL = "https://api.etsy.com/v3/public/oauth/token"
_ALLOWED_READ_SCOPES = frozenset({"listings_r", "transactions_r", "shops_r"})


class EtsyOAuthError(RuntimeError):
    """Sanitized Etsy OAuth failure."""


def new_pkce_pair() -> tuple[str, str]:
    """Return a cryptographically random verifier and its S256 challenge."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    return verifier, challenge


def new_oauth_state() -> str:
    return secrets.token_urlsafe(32)


def build_authorization_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: tuple[str, ...] = ("listings_r", "transactions_r"),
) -> str:
    parsed = urlparse(redirect_uri)
    if not client_id or not state or not code_challenge:
        raise EtsyOAuthError("Etsy OAuth client ID, state, and PKCE challenge are required")
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise EtsyOAuthError("Etsy OAuth redirect URI must be an absolute HTTPS URL")
    if not scopes or len(set(scopes)) != len(scopes) or any(
        scope not in _ALLOWED_READ_SCOPES for scope in scopes
    ):
        raise EtsyOAuthError("Only approved Etsy read-only scopes are allowed")
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"https://www.etsy.com/oauth/connect?{urlencode(params)}"


def verify_callback_state(query: dict[str, str], expected_state: str) -> str:
    if not expected_state or not hmac.compare_digest(query.get("state", ""), expected_state):
        raise EtsyOAuthError("Etsy OAuth state validation failed")
    code = query.get("code", "")
    if not code:
        raise EtsyOAuthError("Etsy OAuth authorization code is missing")
    return code


class EtsyTokenClient:
    """Exchange Etsy authorization codes and refresh expiring OAuth token pairs."""

    def __init__(
        self,
        client_id: str,
        *,
        transport: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not client_id or timeout <= 0:
            raise ValueError("Etsy client ID and positive timeout are required")
        self.client_id = client_id
        self.timeout = timeout
        self._transport = transport or self._http_transport

    def _http_transport(
        self, url: str, data: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        request = Request(
            url,
            data=urlencode(data).encode("utf-8"),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise EtsyOAuthError(f"Etsy token request failed (HTTP {exc.code})") from None
        except (URLError, OSError, TimeoutError):
            raise EtsyOAuthError("Etsy token request failed (network error)") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise EtsyOAuthError("Etsy token response was invalid") from None
        if not isinstance(body, dict):
            raise EtsyOAuthError("Etsy token response was invalid")
        return body

    def _post(self, data: dict[str, str]) -> dict[str, Any]:
        result = self._transport(TOKEN_URL, data, self.timeout)
        if (
            not isinstance(result.get("access_token"), str)
            or not result["access_token"]
            or not isinstance(result.get("refresh_token"), str)
            or not result["refresh_token"]
            or isinstance(result.get("expires_in"), bool)
            or not isinstance(result.get("expires_in"), int)
            or result["expires_in"] <= 0
            or not isinstance(result.get("scope"), str)
        ):
            raise EtsyOAuthError("Etsy token response is missing required token fields")
        granted_scopes = set(result["scope"].split())
        if not granted_scopes or not granted_scopes.issubset(_ALLOWED_READ_SCOPES):
            raise EtsyOAuthError("Etsy granted scopes exceed the approved read-only permissions")
        return result

    def exchange_code(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> dict[str, Any]:
        parsed = urlparse(redirect_uri)
        if not code or not code_verifier:
            raise EtsyOAuthError("Etsy authorization code and PKCE verifier are required")
        if parsed.scheme != "https" or not parsed.netloc:
            raise EtsyOAuthError("Etsy OAuth redirect URI must use HTTPS")
        return self._post({
            "grant_type": "authorization_code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "code": code,
            "code_verifier": code_verifier,
        })

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        if not refresh_token:
            raise EtsyOAuthError("Etsy refresh token is required")
        return self._post({
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "refresh_token": refresh_token,
        })
