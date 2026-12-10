"""Read-only Shopify Admin GraphQL adapter with bounded cursor pagination."""
# ruff: noqa: I001
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.connectors.types import ConnectorStatus, ReadScope, StoreRecord, validate_limit
from app.integrations.shopify.config import ShopifyConfig


PRODUCTS_QUERY = """query Products($first: Int!, $after: String) {
  products(first: $first, after: $after, sortKey: TITLE) {
    edges { node { id title handle status vendor productType createdAt updatedAt } }
    pageInfo { hasNextPage endCursor }
  }
}"""

ORDERS_QUERY = """query Orders($first: Int!, $after: String) {
  orders(first: $first, after: $after, sortKey: CREATED_AT, reverse: true) {
    edges { node { id name createdAt displayFinancialStatus displayFulfillmentStatus
      totalPriceSet { shopMoney { amount currencyCode } } } }
    pageInfo { hasNextPage endCursor }
  }
}"""


class ShopifyAPIError(RuntimeError):
    """Sanitized Shopify API failure; never includes tokens or response headers."""

    def __init__(self, message: str, *, retryable: bool = False, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class ShopifyConnector:
    platform = "shopify"

    def __init__(
        self,
        config: ShopifyConfig,
        *,
        transport: Callable[[str, str, dict[str, Any], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
        page_size: int = 100,
        max_retries: int = 2,
        retry_base_delay: float = 0.25,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 100:
            raise ValueError("page_size must be an integer between 1 and 100")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be an integer between 0 and 5")
        if retry_base_delay < 0 or retry_base_delay > 5:
            raise ValueError("retry_base_delay must be between 0 and 5 seconds")
        self.config = config
        self._transport = transport or self._http_transport
        self.timeout = timeout
        self.page_size = page_size
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.scopes = frozenset(
            scope for scope, granted in (
                (ReadScope.PRODUCTS, "read_products" in config.scopes),
                (ReadScope.ORDERS, "read_orders" in config.scopes),
                (ReadScope.SALES, "read_orders" in config.scopes),
            ) if granted
        )

    @property
    def status(self) -> ConnectorStatus:
        if not self.config.is_configured or not self.scopes:
            return ConnectorStatus.NOT_CONFIGURED
        return ConnectorStatus.READY

    def _http_transport(
        self, url: str, token: str, payload: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Shopify-Access-Token": token,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            retry_after = None
            try:
                retry_after = min(5.0, max(0.0, float(exc.headers.get("Retry-After", "0"))))
            except (TypeError, ValueError, AttributeError):
                pass
            retryable = exc.code == 429 or 500 <= exc.code <= 599
            raise ShopifyAPIError(
                f"Shopify API request failed (HTTP {exc.code})",
                retryable=retryable,
                retry_after=retry_after,
            ) from None
        except (URLError, OSError, TimeoutError):
            raise ShopifyAPIError("Shopify API request failed (network error)", retryable=True) from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ShopifyAPIError("Shopify API returned an invalid JSON response") from None
        if not isinstance(body, dict):
            raise ShopifyAPIError("Shopify API returned an invalid response")
        return body

    def _query(self, query: str, limit: int, required_scope: ReadScope) -> list[dict[str, Any]]:
        validate_limit(limit)
        if self.status is not ConnectorStatus.READY:
            raise RuntimeError("Shopify connector is not configured and ready")
        if required_scope not in self.scopes:
            raise PermissionError(f"Shopify scope is missing: {required_scope.value}")
        url = (
            f"https://{self.config.shop_domain}/admin/api/"
            f"{self.config.api_version}/graphql.json"
        )
        records: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while len(records) < limit:
            first = min(self.page_size, limit - len(records))
            payload = {"query": query, "variables": {"first": first, "after": cursor}}
            for attempt in range(self.max_retries + 1):
                try:
                    body = self._transport(
                        url, self.config.access_token or "", payload, self.timeout
                    )
                    break
                except ShopifyAPIError as exc:
                    if not exc.retryable or attempt >= self.max_retries:
                        raise
                    delay = exc.retry_after
                    if delay is None:
                        delay = min(5.0, self.retry_base_delay * (2 ** attempt))
                    time.sleep(delay)
            if body.get("errors"):
                raise ShopifyAPIError("Shopify GraphQL query returned errors")
            data = body.get("data")
            if not isinstance(data, dict):
                raise ShopifyAPIError("Shopify GraphQL response is missing data")
            collection = data.get("products") or data.get("orders")
            if not isinstance(collection, dict) or not isinstance(collection.get("edges"), list):
                raise ShopifyAPIError("Shopify GraphQL response has an unexpected collection shape")
            for edge in collection["edges"]:
                node = edge.get("node") if isinstance(edge, dict) else None
                if isinstance(node, dict) and isinstance(node.get("id"), str):
                    records.append(node)
                    if len(records) == limit:
                        break
            if len(records) >= limit:
                break
            page_info = collection.get("pageInfo")
            if not isinstance(page_info, dict) or page_info.get("hasNextPage") is not True:
                break
            next_cursor = page_info.get("endCursor")
            if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                raise ShopifyAPIError("Shopify pagination cursor is missing or repeated")
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        return records

    def list_products(self, *, limit: int = 50) -> list[StoreRecord]:
        nodes = self._query(PRODUCTS_QUERY, limit, ReadScope.PRODUCTS)
        return [StoreRecord(self.platform, "product", node["id"], node) for node in nodes]

    def list_orders(self, *, limit: int = 50) -> list[StoreRecord]:
        nodes = self._query(ORDERS_QUERY, limit, ReadScope.ORDERS)
        return [StoreRecord(self.platform, "order", node["id"], node) for node in nodes]

    def list_sales(self, *, limit: int = 50) -> list[StoreRecord]:
        nodes = self._query(ORDERS_QUERY, limit, ReadScope.SALES)
        return [
            StoreRecord(
                self.platform,
                "sale",
                node["id"],
                {
                    "order_name": node.get("name"),
                    "created_at": node.get("createdAt"),
                    "financial_status": node.get("displayFinancialStatus"),
                    "total": node.get("totalPriceSet"),
                },
            )
            for node in nodes
        ]
