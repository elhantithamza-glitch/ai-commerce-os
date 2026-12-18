"""One-time, tenant-scoped PostgreSQL storage for Shopify OAuth CSRF state."""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from app.integrations.shopify.oauth import validate_shop_domain


class ShopifyOAuthStateStore:
    """Store only hashes of short-lived OAuth state tokens.

    State is bound to an owner, account, and pending shop binding. Consumption
    is an atomic UPDATE, so a callback cannot replay the same state token.
    """

    def __init__(self, connection_factory: Callable[[], Any], *, ttl_seconds: int = 600) -> None:
        if not 60 <= ttl_seconds <= 1800:
            raise ValueError("OAuth state TTL must be between 60 and 1800 seconds")
        self._connection_factory = connection_factory
        self._ttl_seconds = ttl_seconds

    @staticmethod
    def _state_hash(state: str) -> str:
        if not isinstance(state, str) or len(state) < 32:
            raise ValueError("high-entropy OAuth state is required")
        return hashlib.sha256(state.encode("utf-8")).hexdigest()

    def create(
        self, *, owner_id: str, account_id: str, shop_domain: str, state: str
    ) -> None:
        if not owner_id.strip() or not account_id.strip() or not validate_shop_domain(shop_domain):
            raise ValueError("valid owner, account, and Shopify shop domain are required")
        digest = self._state_hash(state)
        query = """
            INSERT INTO shopify_oauth_states
                (state_hash, owner_id, account_id, shop_domain, expires_at)
            SELECT %s, b.owner_id, b.account_id, b.shop_domain,
                   NOW() + (%s * INTERVAL '1 second')
            FROM shopify_account_bindings AS b
            WHERE b.owner_id = %s
              AND b.account_id = %s
              AND b.shop_domain = %s
              AND b.verification_status = 'pending'
            RETURNING state_hash
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(
                query, (digest, self._ttl_seconds, owner_id, account_id, shop_domain)
            )
            row = cursor.fetchone()
        if row is None:
            raise LookupError("Pending Shopify binding not found for authenticated account")

    def consume(
        self, *, owner_id: str, account_id: str, shop_domain: str, state: str
    ) -> bool:
        if not owner_id.strip() or not account_id.strip() or not validate_shop_domain(shop_domain):
            raise ValueError("valid owner, account, and Shopify shop domain are required")
        digest = self._state_hash(state)
        query = """
            UPDATE shopify_oauth_states
            SET consumed_at = NOW()
            WHERE state_hash = %s
              AND owner_id = %s
              AND account_id = %s
              AND shop_domain = %s
              AND consumed_at IS NULL
              AND expires_at > NOW()
            RETURNING state_hash
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (digest, owner_id, account_id, shop_domain))
            row = cursor.fetchone()
        return row is not None


    def resolve_identity(self, *, shop_domain: str, state: str) -> tuple[str, str] | None:
        """Resolve the tenant/account for a signed callback without consuming state.

        The caller must validate Shopify's callback HMAC before calling this
        method. The callback service subsequently consumes the same state
        atomically, so concurrent/replayed callbacks cannot complete twice.
        """
        if not validate_shop_domain(shop_domain):
            raise ValueError("valid Shopify shop domain is required")
        digest = self._state_hash(state)
        query = """
            SELECT owner_id, account_id
            FROM shopify_oauth_states
            WHERE state_hash = %s
              AND shop_domain = %s
              AND consumed_at IS NULL
              AND expires_at > NOW()
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (digest, shop_domain))
            row = cursor.fetchone()
        return (row[0], row[1]) if row is not None else None
