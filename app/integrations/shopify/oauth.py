"""Security helpers for Shopify standalone-app OAuth and expiring tokens."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


class ShopifyOAuthError(RuntimeError):
    """Sanitized OAuth failure."""


def new_oauth_state() -> str:
    """Create high-entropy CSRF state; persist it in a server-side session."""
    return secrets.token_urlsafe(32)


def validate_shop_domain(shop: str) -> bool:
    parsed = urlparse("https://" + shop)
    host = parsed.hostname or ""
    return (
        parsed.scheme == "https" and host == shop and host.endswith(".myshopify.com")
        and len(host) <= 253 and host.count(".") == 2
        and all(part and part.replace("-", "").isalnum() for part in host.split("."))
    )


_ALLOWED_READ_SCOPES = frozenset({"read_products", "read_orders"})


def build_authorization_url(
    shop: str, client_id: str, redirect_uri: str, state: str,
    scopes: tuple[str, ...] = ("read_products", "read_orders"),
) -> str:
    """Build a least-privilege offline OAuth authorization URL."""
    parsed_redirect = urlparse(redirect_uri)
    if not validate_shop_domain(shop):
        raise ShopifyOAuthError("Shopify shop domain is invalid")
    if not client_id or not state:
        raise ShopifyOAuthError("OAuth client ID and state are required")
    if parsed_redirect.scheme != "https" or not parsed_redirect.netloc or parsed_redirect.username or parsed_redirect.password:
        raise ShopifyOAuthError("OAuth redirect URI must be an absolute HTTPS URL")
    if not scopes or any(scope not in _ALLOWED_READ_SCOPES for scope in scopes):
        raise ShopifyOAuthError("Only approved read-only Shopify scopes are allowed")
    if len(set(scopes)) != len(scopes):
        raise ShopifyOAuthError("Duplicate Shopify scopes are not allowed")
    params = {
        "client_id": client_id,
        "scope": ",".join(scopes),
        "redirect_uri": redirect_uri,
        "state": state,
    }
    return f"https://{shop}/admin/oauth/authorize?{urlencode(params)}"


def verify_oauth_callback(query: dict[str, str], client_secret: str, expected_state: str) -> str:
    """Validate Shopify callback HMAC and session state; return validated shop domain."""
    if not client_secret or not expected_state:
        raise ShopifyOAuthError("OAuth configuration or session state is missing")
    if not hmac.compare_digest(query.get("state", ""), expected_state):
        raise ShopifyOAuthError("OAuth state validation failed")
    shop = query.get("shop", "")
    if not validate_shop_domain(shop):
        raise ShopifyOAuthError("OAuth shop domain is invalid")
    message = "&".join(
        f"{key}={value}" for key, value in sorted(query.items())
        if key not in {"hmac", "signature"}
    )
    digest = hmac.new(client_secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    if not query.get("hmac") or not hmac.compare_digest(digest, query["hmac"]):
        raise ShopifyOAuthError("OAuth callback signature validation failed")
    if not query.get("code"):
        raise ShopifyOAuthError("OAuth authorization code is missing")
    return shop


class ShopifyTokenClient:
    """Exchange authorization codes and rotate expiring offline refresh tokens."""

    def __init__(
        self, client_id: str, client_secret: str, *,
        transport: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not client_id or not client_secret or timeout <= 0:
            raise ValueError("valid Shopify OAuth credentials and timeout are required")
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout
        self._transport = transport or self._http_transport

    def _http_transport(self, url: str, data: dict[str, str], timeout: float) -> dict[str, Any]:
        request = Request(
            url, data=urlencode(data).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode())
        except HTTPError as exc:
            raise ShopifyOAuthError(f"Shopify token request failed (HTTP {exc.code})") from None
        except (URLError, OSError, TimeoutError):
            raise ShopifyOAuthError("Shopify token request failed (network error)") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ShopifyOAuthError("Shopify token response was invalid") from None
        if not isinstance(body, dict):
            raise ShopifyOAuthError("Shopify token response was invalid")
        return body

    def _post(self, shop: str, data: dict[str, str]) -> dict[str, Any]:
        if not validate_shop_domain(shop):
            raise ShopifyOAuthError("Shopify shop domain is invalid")
        result = self._transport(f"https://{shop}/admin/oauth/access_token", data, self.timeout)
        if not isinstance(result.get("access_token"), str) or not isinstance(result.get("expires_in"), int):
            raise ShopifyOAuthError("Shopify did not return an expiring access token")
        if not isinstance(result.get("refresh_token"), str) or not isinstance(result.get("refresh_token_expires_in"), int):
            raise ShopifyOAuthError("Shopify did not return an expiring refresh token")
        if not isinstance(result.get("scope"), str):
            raise ShopifyOAuthError("Shopify token response is missing granted scopes")
        return result

    def exchange_code(self, shop: str, code: str) -> dict[str, Any]:
        if not code:
            raise ShopifyOAuthError("OAuth authorization code is missing")
        return self._post(shop, {
            "client_id": self.client_id, "client_secret": self.client_secret,
            "code": code, "expiring": "1",
        })

    def refresh(self, shop: str, refresh_token: str) -> dict[str, Any]:
        if not refresh_token:
            raise ShopifyOAuthError("Shopify refresh token is missing")
        return self._post(shop, {
            "client_id": self.client_id, "client_secret": self.client_secret,
            "grant_type": "refresh_token", "refresh_token": refresh_token,
        })
