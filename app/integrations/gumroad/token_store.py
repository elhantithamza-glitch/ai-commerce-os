"""Encrypted local vault for long-lived Gumroad access tokens."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class GumroadTokenStoreError(RuntimeError):
    """Sanitized Gumroad token storage failure."""


class EncryptedGumroadTokenStore:
    """Encrypt a Gumroad token at rest; keep the Fernet key outside SQLite."""

    def __init__(self, database_path: str | Path, encryption_key: str) -> None:
        if not encryption_key:
            raise ValueError("Gumroad token encryption key is required")
        try:
            self._cipher = Fernet(encryption_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise ValueError("Gumroad token encryption key is invalid") from None
        self.database_path = str(database_path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS gumroad_tokens (
                        account_key TEXT PRIMARY KEY,
                        encrypted_token BLOB NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )"""
                )
        except sqlite3.Error:
            raise GumroadTokenStoreError("Could not initialize Gumroad token storage") from None

    def save(self, account_key: str, access_token: str) -> None:
        if not isinstance(account_key, str) or not account_key.strip():
            raise ValueError("Gumroad account key is required")
        if not isinstance(access_token, str) or not access_token.strip():
            raise ValueError("Gumroad access token is required")
        encrypted = self._cipher.encrypt(access_token.encode("utf-8"))
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    """INSERT INTO gumroad_tokens(account_key, encrypted_token)
                       VALUES (?, ?)
                       ON CONFLICT(account_key) DO UPDATE SET
                         encrypted_token=excluded.encrypted_token,
                         updated_at=CURRENT_TIMESTAMP""",
                    (account_key, encrypted),
                )
        except sqlite3.Error:
            raise GumroadTokenStoreError("Could not save Gumroad token") from None

    def get(self, account_key: str) -> str | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT encrypted_token FROM gumroad_tokens WHERE account_key = ?",
                    (account_key,),
                ).fetchone()
        except sqlite3.Error:
            raise GumroadTokenStoreError("Could not read Gumroad token storage") from None
        if row is None:
            return None
        try:
            return self._cipher.decrypt(row[0]).decode("utf-8")
        except (InvalidToken, UnicodeDecodeError):
            raise GumroadTokenStoreError("Gumroad token record could not be decrypted") from None

    def delete(self, account_key: str) -> bool:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "DELETE FROM gumroad_tokens WHERE account_key = ?", (account_key,)
                )
                return cursor.rowcount > 0
        except sqlite3.Error:
            raise GumroadTokenStoreError("Could not delete Gumroad token record") from None
