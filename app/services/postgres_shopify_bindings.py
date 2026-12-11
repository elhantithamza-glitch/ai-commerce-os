"""PostgreSQL persistence for tenant-scoped Shopify account bindings."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.services.shopify_bindings import ShopifyAccountBinding


class PostgresShopifyAccountBindingRepository:
    def __init__(self, connection_factory: Callable[[], Any]) -> None:
        self._connection_factory = connection_factory

    def create_pending(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding:
        query = """
            INSERT INTO shopify_account_bindings
                (owner_id, account_id, shop_domain, verification_status, verified_at)
            SELECT owner_id, id, %s, 'pending', NULL
            FROM store_accounts
            WHERE owner_id = %s AND id = %s AND platform = 'shopify'
            RETURNING account_id, owner_id, shop_domain, verification_status, verified_at
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (shop_domain, owner_id, account_id))
            row = cursor.fetchone()
        if row is None:
            raise ValueError("Shopify account not found for authenticated tenant")
        return ShopifyAccountBinding(*row)

    def mark_verified(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding:
        """Verify only the exact pending binding after the OAuth service validates it."""
        query = """
            UPDATE shopify_account_bindings
            SET verification_status = 'verified',
                verified_at = NOW(),
                updated_at = NOW()
            WHERE owner_id = %s
              AND account_id = %s
              AND shop_domain = %s
              AND verification_status = 'pending'
            RETURNING account_id, owner_id, shop_domain, verification_status, verified_at
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (owner_id, account_id, shop_domain))
            row = cursor.fetchone()
        if row is None:
            raise LookupError("Pending Shopify binding not found for authenticated tenant")
        return ShopifyAccountBinding(*row)

    def get_verified_for_account(
        self, *, owner_id: str, account_id: str
    ) -> ShopifyAccountBinding | None:
        query = """
            SELECT account_id, owner_id, shop_domain, verification_status, verified_at
            FROM shopify_account_bindings
            WHERE owner_id = %s AND account_id = %s AND verification_status = 'verified'
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (owner_id, account_id))
            row = cursor.fetchone()
        return ShopifyAccountBinding(*row) if row is not None else None
