"""PostgreSQL store-account metadata repository; never persists access tokens."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.services.accounts import StoreAccount


class PostgresStoreAccountRepository:
    def __init__(self, connection_factory: Callable[[], Any]) -> None:
        self._connection_factory = connection_factory

    def create(self, account: StoreAccount) -> StoreAccount:
        query = """
            INSERT INTO store_accounts
                (id, owner_id, platform, external_account_id, display_name, connection_status)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, owner_id, platform, external_account_id, display_name, connection_status
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (
                account.id, account.owner_id, account.platform, account.external_account_id,
                account.display_name, account.connection_status,
            ))
            row = cursor.fetchone()
        return StoreAccount(*row)

    def list_for_owner(self, owner_id: str) -> list[StoreAccount]:
        query = """
            SELECT id, owner_id, platform, external_account_id, display_name, connection_status
            FROM store_accounts WHERE owner_id = %s ORDER BY created_at, id
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (owner_id,))
            rows = cursor.fetchall()
        return [StoreAccount(*row) for row in rows]

    def set_status(self, owner_id: str, account_id: str, status: str) -> bool:
        query = """
            UPDATE store_accounts SET connection_status = %s, updated_at = NOW()
            WHERE owner_id = %s AND id = %s
        """
        with self._connection_factory() as connection, connection.cursor() as cursor:
            cursor.execute(query, (status, owner_id, account_id))
            return cursor.rowcount == 1
