"""eBay OAuth token exchange and refresh helpers."""
import base64
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.integrations.ebay.config import EbayConfig


def _token_endpoint(environment: str) -> str:
    host = "api.sandbox.ebay.com" if environment == "sandbox" else "api.ebay.com"
    return f"https://{host}/identity/v1/oauth2/token"


def _request_token(config: EbayConfig, form: dict[str, str], timeout: float) -> dict:
    if not config.is_configured:
        raise RuntimeError("eBay OAuth configuration is incomplete")
    credentials = f"{config.client_id}:{config.client_secret}".encode()
    authorization = base64.b64encode(credentials).decode("ascii")
    request = Request(
        _token_endpoint(config.environment),
        data=urlencode(form).encode("utf-8"),
        headers={
            "Authorization": f"Basic {authorization}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        # Do not include request headers, credentials, or token values in errors.
        status = getattr(exc, "code", None)
        if status:
            raise RuntimeError(f"eBay OAuth token request failed (HTTP {status})") from None
        raise RuntimeError("eBay OAuth token request failed") from None
    if not isinstance(payload, dict) or not payload.get("access_token"):
        raise RuntimeError("eBay OAuth returned an invalid token response")
    return payload


def exchange_authorization_code(
    config: EbayConfig, code: str, timeout: float = 15
) -> dict:
    """Exchange a one-time authorization code for user access/refresh tokens."""
    if not code or len(code) > 1024:
        raise ValueError("A valid authorization code is required")
    return _request_token(
        config,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": config.redirect_uri or "",
        },
        timeout,
    )


def refresh_user_access_token(
    config: EbayConfig, refresh_token: str, timeout: float = 15
) -> dict:
    """Mint a new user access token from an existing refresh token."""
    if not refresh_token:
        raise ValueError("A refresh token is required")
    form = {"grant_type": "refresh_token", "refresh_token": refresh_token}
    if config.scopes:
        form["scope"] = " ".join(config.scopes)
    return _request_token(config, form, timeout)
