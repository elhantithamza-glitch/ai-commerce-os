"""Read-only, idempotent synchronization across registered commerce stores."""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Protocol

from app.connectors.registry import ConnectorRegistry
from app.connectors.types import StoreRecord, validate_limit


@dataclass(frozen=True, slots=True)
class SyncResult:
    platform: str
    record_type: str
    fetched: int
    stored: int
    status: str
    error: str | None = None


class SyncRepository(Protocol):
    """Persistence contract; implementations must upsert on the stable record key."""

    def upsert_records(self, account_id: str, records: list[StoreRecord]) -> int: ...


class SyncService:
    """Fetch and persist read-only products, orders, and sales for one account."""

    _READERS: ClassVar[dict[str, str]] = {
        "products": "list_products",
        "orders": "list_orders",
        "sales": "list_sales",
    }

    def __init__(self, registry: ConnectorRegistry, repository: SyncRepository) -> None:
        self.registry = registry
        self.repository = repository

    def sync_account(
        self, platform: str, account_id: str, *, limit: int = 50
    ) -> list[SyncResult]:
        validate_limit(limit)
        if not account_id or not account_id.strip():
            raise ValueError("account_id is required")
        connector = self.registry.get(platform)
        results: list[SyncResult] = []
        for record_type, method_name in self._READERS.items():
            reader = getattr(connector, method_name)
            try:
                records = reader(limit=limit)
                if any(
                    record.platform != connector.platform
                    or record.record_type != record_type[:-1] if record_type != "sales"
                    else record.platform != connector.platform or record.record_type != "sale"
                    for record in records
                ):
                    raise ValueError("connector returned records outside the requested scope")
                stored = self.repository.upsert_records(account_id, records)
                results.append(
                    SyncResult(connector.platform, record_type, len(records), stored, "succeeded")
                )
            except Exception as exc:  # noqa: BLE001 - isolate each store read failure
                # Do not leak exception strings: HTTP clients may contain secrets or URLs.
                results.append(
                    SyncResult(connector.platform, record_type, 0, 0, "failed",
                               type(exc).__name__)
                )
        return results
