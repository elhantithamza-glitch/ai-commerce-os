"""Shared types and protocol for commerce platform adapters."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable


class ConnectorStatus(StrEnum):
    NOT_CONFIGURED = "not_configured"
    READY = "ready"
    DISABLED = "disabled"
    ERROR = "error"


class ReadScope(StrEnum):
    PRODUCTS = "products:read"
    ORDERS = "orders:read"
    SALES = "sales:read"


@dataclass(frozen=True, slots=True)
class StoreRecord:
    platform: str
    record_type: str
    external_id: str
    data: dict[str, Any]


@runtime_checkable
class StoreConnector(Protocol):
    """Adapter contract intentionally exposes no write or financial methods."""
    platform: str
    status: ConnectorStatus
    scopes: frozenset[ReadScope]

    def list_products(self, *, limit: int = 50) -> list[StoreRecord]: ...
    def list_orders(self, *, limit: int = 50) -> list[StoreRecord]: ...
    def list_sales(self, *, limit: int = 50) -> list[StoreRecord]: ...


def validate_limit(limit: int) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise TypeError("limit must be an integer")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
