"""Tenant-scoped encrypted PostgreSQL storage for Shopify OAuth credentials."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.integrations.shopify.oauth import validate_shop_domain

_REQUIRED_FIELDS = {
    "access_token", "expires_in", "refresh_token", "refresh_token_expires_in", "scope",
}


class ShopifyCredentialStoreError(RuntimeError):
    """Sanitized credential persistence or decryption failure."""


class PostgresShopifyCredentialStore:
    """Persist encrypted token bundles, scoped to a verified owner/account binding.

    The Fernet key must be supplied from a secret manager or environment variable;
    it is never stored in PostgreSQL. This class deliberately has no domain-only
    lookup method, preventing cross-tenant credential resolution.
    """

    def __init__(self, connection_factory: Callable[[], Any], encryption_key: str) -> None:
        if not encryption_key:
            raise ValueError("Shopify credential encryption key is required")
        try:
            self._cipher = Fernet(encryption_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise ValueError("Shopify credential encryption key is invalid") from None
        self._connection_factory = connection_factory

    @staticmethod
    def _validate_bundle(shop_domain: str, token_bundle: dict[str, Any]) -> bytes:
        if (
            not validate_shop_domain(shop_domain)
            or not isinstance(token_bundle, dict)
            or not _REQUIRED_FIELDS.issubset(token_bundle)
        ):
            raise ValueError("Shop domain and complete expiring token bundle are required")
        if any(
            not isinstance(token_bundle[field], str) or not token_bundle[field]
            for field in ("access_token", "refresh_token", "scope")
        ):
            raise ValueError("Token values and granted scopes must be non-empty strings")
        if any(
            isinstance(token_bundle[field], bool)
            or not isinstance(token_bundle[field], int)
            or token_bundle[field] <= 0
            for field in ("expires_in", "refresh_token_expires_in")
        ):
            raise ValueError("Token expiry values must be positive integers")
        payload = {field: token_bundle[field] for field in _REQUIRED_FIELDS}
        return json.dumps(payload, separators=(",", ":")).encode("utf-8")

    def save_for_account(
        self, *, owner_id: str, account_id: str, shop_domain: str,
        token_bundle: dict[str, Any], oauth_state: str,
    ) -> None:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")
        if not isinstance(oauth_state, str) or len(oauth_state) < 32:
            raise ValueError("high-entropy OAuth state is required")
        state_hash = hashlib.sha256(oauth_state.encode("utf-8")).hexdigest()
        encrypted = self._cipher.encrypt(self._validate_bundle(shop_domain, token_bundle))
        query = """
            INSERT INTO shopify_account_credentials
                (owner_id, account_id, shop_domain, encrypted_payload,
                 access_expires_at, refresh_expires_at)
            SELECT b.owner_id, b.account_id, b.shop_domain, %s,
                   NOW() + (%s * INTERVAL '1 second'),
                   NOW() + (%s * INTERVAL '1 second')
            FROM shopify_account_bindings AS b
            JOIN shopify_oauth_states AS s
              ON s.owner_id = b.owner_id
             AND s.account_id = b.account_id
             AND s.shop_domain = b.shop_domain
            WHERE b.owner_id = %s
              AND b.account_id = %s
              AND b.shop_domain = %s
              AND b.verification_status = 'pending'
              AND s.state_hash = %s
              AND s.consumed_at IS NOT NULL
              AND s.expires_at > NOW()
            ON CONFLICT (account_id) DO UPDATE SET
                encrypted_payload = EXCLUDED.encrypted_payload,
                access_expires_at = EXCLUDED.access_expires_at,
                refresh_expires_at = EXCLUDED.refresh_expires_at,
                updated_at = NOW()
            WHERE shopify_account_credentials.owner_id = EXCLUDED.owner_id
              AND shopify_account_credentials.shop_domain = EXCLUDED.shop_domain
            RETURNING account_id
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(
                query,
                (
                    encrypted,
                    token_bundle["expires_in"],
                    token_bundle["refresh_token_expires_in"],
                    owner_id,
                    account_id,
                    shop_domain,
                    state_hash,
                ),
            )
            row = cursor.fetchone()
        if row is None:
            raise LookupError(
                "Consumed OAuth state and pending Shopify binding not found for authenticated account"
            )

    def get_for_account(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> dict[str, Any] | None:
        if not owner_id.strip() or not account_id.strip() or not validate_shop_domain(shop_domain):
            raise ValueError("valid owner, account, and Shopify shop domain are required")
        query = """
            SELECT c.encrypted_payload
            FROM shopify_account_credentials AS c
            JOIN shopify_account_bindings AS b
              ON b.owner_id = c.owner_id
             AND b.account_id = c.account_id
             AND b.shop_domain = c.shop_domain
            WHERE c.owner_id = %s
              AND c.account_id = %s
              AND c.shop_domain = %s
              AND b.verification_status = 'verified'
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (owner_id, account_id, shop_domain))
            row = cursor.fetchone()
        if row is None:
            return None
        try:
            payload = self._cipher.decrypt(bytes(row[0]))
            result = json.loads(payload)
        except (InvalidToken, json.JSONDecodeError, TypeError, ValueError):
            raise ShopifyCredentialStoreError(
                "Shopify credential record could not be decrypted"
            ) from None
        if not isinstance(result, dict) or not _REQUIRED_FIELDS.issubset(result):
            raise ShopifyCredentialStoreError("Shopify credential record is invalid")
        return result

    def delete_for_account(self, *, owner_id: str, account_id: str) -> bool:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")
        query = """
            DELETE FROM shopify_account_credentials
            WHERE owner_id = %s AND account_id = %s
            RETURNING account_id
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (owner_id, account_id))
            return cursor.fetchone() is not None
