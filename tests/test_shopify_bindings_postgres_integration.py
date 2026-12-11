"""Real PostgreSQL Shopify binding migration tests; skipped without TEST_DATABASE_URL."""
from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.services.postgres_shopify_bindings import PostgresShopifyAccountBindingRepository
from app.services.shopify_bindings import ShopifyAccountBindingService

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not configured")


def test_shopify_binding_migration_enforces_tenant_account_and_unique_shop():
    schema = "shopify_binding_test_" + uuid4().hex
    assert re.fullmatch(r"[a-z0-9_]+", schema)

    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f'CREATE SCHEMA "{schema}"')

    def connect():
        return psycopg.connect(DATABASE_URL, options=f"-c search_path={schema}")

    try:
        with connect() as conn:
            conn.execute(Path("migrations/001_initial.sql").read_text())
            conn.execute(Path("migrations/005_shopify_account_bindings.sql").read_text())
            conn.execute(
                """INSERT INTO store_accounts
                   (id, owner_id, platform, external_account_id, display_name)
                   VALUES
                   ('account-a', 'tenant-a', 'shopify', 'shop-a', 'Shop A'),
                   ('account-b', 'tenant-b', 'shopify', 'shop-b', 'Shop B'),
                   ('account-c', 'tenant-a', 'etsy', 'etsy-a', 'Etsy A')"""
            )

        service = ShopifyAccountBindingService(
            PostgresShopifyAccountBindingRepository(connect)
        )
        pending = service.register_pending(
            owner_id="tenant-a",
            account_id="account-a",
            shop_domain=" SHOP-A.MYSHOPIFY.COM ",
        )
        assert pending.shop_domain == "shop-a.myshopify.com"
        assert pending.verification_status == "pending"
        assert service.get_verified_for_account(
            owner_id="tenant-a", account_id="account-a"
        ) is None
        assert service.get_verified_for_account(
            owner_id="tenant-b", account_id="account-a"
        ) is None

        with pytest.raises(ValueError, match="Shopify account not found"):
            service.register_pending(
                owner_id="tenant-b",
                account_id="account-a",
                shop_domain="other.myshopify.com",
            )

        with pytest.raises(psycopg.errors.UniqueViolation):
            service.register_pending(
                owner_id="tenant-b",
                account_id="account-b",
                shop_domain="shop-a.myshopify.com",
            )

        with pytest.raises(ValueError, match="Shopify account not found"):
            service.register_pending(
                owner_id="tenant-a",
                account_id="account-c",
                shop_domain="etsy.myshopify.com",
            )
    finally:
        with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
