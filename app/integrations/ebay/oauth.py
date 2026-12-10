"""eBay OAuth authorization URL and signed state helpers.

Token exchange and persistence are intentionally separate follow-up steps.
"""
import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import urlencode

from app.integrations.ebay.config import EbayConfig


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


def verify_oauth_state(state: str, secret: str, *, max_age_seconds: int = 600,
                       now: int | None = None) -> bool:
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
        raise RuntimeError("eBay OAuth configuration is incomplete")
    host = ("https://auth.sandbox.ebay.com" if config.environment == "sandbox"
            else "https://auth.ebay.com")
    params = {
        "client_id": config.client_id,
        "response_type": "code",
        "redirect_uri": config.redirect_uri,
        "scope": " ".join(config.scopes),
        "state": state,
    }
    return f"{host}/oauth2/authorize?{urlencode(params)}"
