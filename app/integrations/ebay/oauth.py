"""eBay OAuth 2.0 authorization-code and signed-state helpers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.integrations.ebay.config import EBAY_READ_SCOPES, EbayConfig


class EbayOAuthError(RuntimeError):
    """Sanitized eBay OAuth failure."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def create_oauth_state(secret: str, *, now: int | None = None) -> str:
    if len(secret) < 32:
        raise ValueError("OAuth state secret must contain at least 32 characters")
    issued = int(time.time() if now is None else now)
    nonce = secrets.token_urlsafe(24)
    payload = f"{issued}.{nonce}"
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return f"{_b64(payload.encode())}.{_b64(signature)}"


def verify_oauth_state(
    state: str, secret: str, *, max_age_seconds: int = 600, now: int | None = None,
) -> bool:
    if len(secret) < 32 or max_age_seconds <= 0:
        return False
    try:
        payload_part, signature_part = state.split(".", 1)
        payload = base64.urlsafe_b64decode(payload_part + "=" * (-len(payload_part) % 4))
        supplied = base64.urlsafe_b64decode(signature_part + "=" * (-len(signature_part) % 4))
        issued_text, nonce = payload.decode().split(".", 1)
        issued = int(issued_text)
        if not nonce:
            return False
    except (ValueError, UnicodeDecodeError):
        return False
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).digest()
    current = int(time.time() if now is None else now)
    age = current - issued
    return hmac.compare_digest(expected, supplied) and 0 <= age <= max_age_seconds


def build_authorization_url(config: EbayConfig, state: str) -> str:
    if not config.is_configured:
        raise EbayOAuthError("eBay OAuth configuration is incomplete")
    if not state:
        raise EbayOAuthError("OAuth state is required")
    if any(scope not in EBAY_READ_SCOPES for scope in config.scopes):
        raise EbayOAuthError("Only approved eBay read-only scopes are allowed")
    host = (
        "https://auth.sandbox.ebay.com"
        if config.environment == "sandbox"
        else "https://auth.ebay.com"
    )
    params = {
        "client_id": config.client_id or "",
        "response_type": "code",
        "redirect_uri": config.redirect_uri or "",
        "scope": " ".join(config.scopes),
        "state": state,
    }
    return f"{host}/oauth2/authorize?{urlencode(params)}"


def verify_callback_state(query: dict[str, str], expected_state: str) -> str:
    if not expected_state or not hmac.compare_digest(query.get("state", ""), expected_state):
        raise EbayOAuthError("eBay OAuth state validation failed")
    if query.get("error"):
        raise EbayOAuthError("eBay authorization was denied")
    code = query.get("code", "")
    if not code:
        raise EbayOAuthError("eBay authorization code is missing")
    return code


class EbayTokenClient:
    """Exchange user authorization codes and refresh tokens using Basic auth."""

    def __init__(
        self, config: EbayConfig, *,
        transport: Callable[[str, dict[str, str], dict[str, str], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not config.client_id or not config.client_secret or timeout <= 0:
            raise ValueError("valid eBay OAuth credentials and timeout are required")
        self.config = config
        self.timeout = timeout
        self._transport = transport or self._http_transport

    def _http_transport(
        self, url: str, data: dict[str, str], headers: dict[str, str], timeout: float,
    ) -> dict[str, Any]:
        request = Request(
            url, data=urlencode(data).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise EbayOAuthError(f"eBay token request failed (HTTP {exc.code})") from None
        except (URLError, OSError, TimeoutError):
            raise EbayOAuthError("eBay token request failed (network error)") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise EbayOAuthError("eBay token response was invalid") from None
        if not isinstance(body, dict):
            raise EbayOAuthError("eBay token response was invalid")
        return body

    def _post(self, data: dict[str, str]) -> dict[str, Any]:
        credentials = f"{self.config.client_id}:{self.config.client_secret}".encode()
        basic = base64.b64encode(credentials).decode("ascii")
        headers = {
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }
        result = self._transport(
            f"{self.config.identity_base_url}/identity/v1/oauth2/token",
            data, headers, self.timeout,
        )
        if not isinstance(result.get("access_token"), str) or not result["access_token"]:
            raise EbayOAuthError("eBay did not return an access token")
        expires = result.get("expires_in")
        if isinstance(expires, bool) or not isinstance(expires, int) or expires <= 0:
            raise EbayOAuthError("eBay token expiry is invalid")
        granted = result.get("scope")
        if granted is not None and (
            not isinstance(granted, str)
            or not set(granted.split()).issubset(EBAY_READ_SCOPES)
        ):
            raise EbayOAuthError("eBay granted scopes include unapproved permissions")
        return result

    def exchange_code(self, code: str) -> dict[str, Any]:
        if not code:
            raise EbayOAuthError("eBay authorization code is missing")
        return self._post({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.config.redirect_uri or "",
        })

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        if not refresh_token:
            raise EbayOAuthError("eBay refresh token is missing")
        return self._post({
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "scope": " ".join(self.config.scopes),
        })
