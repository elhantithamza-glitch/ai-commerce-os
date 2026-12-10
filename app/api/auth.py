"""Authentication helpers: static service token and verified HS256 user JWTs."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Annotated, Any

from fastapi import Header, HTTPException, status


def require_api_token(authorization: Annotated[str | None, Header()] = None) -> None:
    expected = os.getenv("AI_COMMERCE_API_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="API authentication is not configured")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def get_current_owner(authorization: str | None = Header(default=None)) -> str:
    """Verify an HS256 JWT and return its subject; never trust caller-supplied owner IDs."""
    secret = os.getenv("AI_COMMERCE_JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="User authentication is not configured")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=401, detail="Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        encoded_header, encoded_payload, encoded_signature = token.split(".")
        header = json.loads(_b64url_decode(encoded_header))
        claims: dict[str, Any] = json.loads(_b64url_decode(encoded_payload))
        if header != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("unsupported JWT header")
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
        expected = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        supplied = _b64url_decode(encoded_signature)
        if not hmac.compare_digest(expected, supplied):
            raise ValueError("invalid signature")
        subject = claims.get("sub")
        expires = claims.get("exp")
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("missing subject")
        if not isinstance(expires, (int, float)) or expires <= time.time():
            raise ValueError("expired token")
        issuer = os.getenv("AI_COMMERCE_JWT_ISSUER")
        audience = os.getenv("AI_COMMERCE_JWT_AUDIENCE")
        if issuer and claims.get("iss") != issuer:
            raise ValueError("invalid issuer")
        if audience:
            claim_aud = claims.get("aud")
            audiences = claim_aud if isinstance(claim_aud, list) else [claim_aud]
            if audience not in audiences:
                raise ValueError("invalid audience")
        return subject
    except (ValueError, TypeError, KeyError, json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(
            status_code=401, detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
