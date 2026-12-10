"""Authentication helpers for user and service-to-service JWTs."""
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
    decoded = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    # Reject non-canonical encodings: alternate final characters can decode
    # to identical bytes when unused base64 padding bits are not zero.
    if base64.urlsafe_b64encode(decoded).rstrip(b"=").decode("ascii") != value:
        raise ValueError("non-canonical base64url encoding")
    return decoded


def _verified_hs256_claims(token: str, secret: str) -> dict[str, Any]:
    if len(secret.encode("utf-8")) < 32:
        raise ValueError("signing secret is not configured")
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
    expires = claims.get("exp")
    if not isinstance(expires, (int, float)) or expires <= time.time():
        raise ValueError("expired token")
    return claims


def _bearer_token(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=401,
            detail="Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token


def get_current_owner(authorization: str | None = Header(default=None)) -> str:
    """Verify a user HS256 JWT and return its subject."""
    secret = os.getenv("AI_COMMERCE_JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="User authentication is not configured")
    token = _bearer_token(authorization)
    try:
        claims = _verified_hs256_claims(token, secret)
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("missing subject")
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


def get_service_owner(
    authorization: str | None = Header(default=None),
) -> str:
    """Validate a dedicated service JWT and return its tenant-bound owner subject.

    Unlike user JWTs, service credentials require an explicit issuer, audience,
    and scope. The subject is the immutable owner/tenant ID mapped by the issuer.
    """
    secret = os.getenv("AI_COMMERCE_SERVICE_JWT_SECRET", "")
    issuer = os.getenv("AI_COMMERCE_SERVICE_JWT_ISSUER", "")
    audience = os.getenv("AI_COMMERCE_SERVICE_JWT_AUDIENCE", "")
    if len(secret.encode("utf-8")) < 32 or not issuer or not audience:
        raise HTTPException(
            status_code=503, detail="Service authentication is not configured"
        )
    token = _bearer_token(authorization)
    try:
        claims = _verified_hs256_claims(token, secret)
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("missing tenant subject")
        if claims.get("iss") != issuer:
            raise ValueError("invalid service issuer")
        claim_aud = claims.get("aud")
        audiences = claim_aud if isinstance(claim_aud, list) else [claim_aud]
        if audience not in audiences:
            raise ValueError("invalid service audience")
        raw_scopes = claims.get("scope", [])
        scopes = raw_scopes.split() if isinstance(raw_scopes, str) else raw_scopes
        if not isinstance(scopes, list) or not all(isinstance(item, str) for item in scopes):
            raise ValueError("invalid service scopes")
        if "commerce:accounts:read" not in scopes:
            raise ValueError("missing required scope")
        return subject
    except (ValueError, TypeError, KeyError, json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(
            status_code=401, detail="Invalid or unauthorized service token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
