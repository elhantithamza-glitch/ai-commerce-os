"""Read-only Shopify Admin GraphQL adapter with injectable transport."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.connectors.types import ConnectorStatus, ReadScope, StoreRecord, validate_limit
from app.integrations.shopify.config import ShopifyConfig


PRODUCTS_QUERY = """query Products($first: Int!) {
  products(first: $first, sortKey: TITLE) {
    edges { node { id title handle status vendor productType createdAt updatedAt } }
  }
}"""

ORDERS_QUERY = """query Orders($first: Int!) {
  orders(first: $first, sortKey: CREATED_AT, reverse: true) {
    edges { node { id name createdAt displayFinancialStatus displayFulfillmentStatus
      totalPriceSet { shopMoney { amount currencyCode } } } }
  }
}"""


class ShopifyAPIError(RuntimeError):
    """Sanitized Shopify API failure; never includes tokens or response headers."""


class ShopifyConnector:
    platform = "shopify"

    def __init__(
        self,
        config: ShopifyConfig,
        *,
        transport: Callable[[str, str, dict[str, Any], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.config = config
        self._transport = transport or self._http_transport
        self.timeout = timeout
        self.scopes = frozenset(
            scope for scope, granted in (
                (ReadScope.PRODUCTS, "read_products" in config.scopes),
                (ReadScope.ORDERS, "read_orders" in config.scopes),
                (ReadScope.SALES, "read_orders" in config.scopes),
            ) if granted
        )

    @property
    def status(self) -> ConnectorStatus:
        if not self.config.is_configured:
            return ConnectorStatus.NOT_CONFIGURED
        if not self.scopes:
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
            raise ShopifyAPIError(f"Shopify API request failed (HTTP {exc.code})") from None
        except (URLError, OSError, TimeoutError):
            raise ShopifyAPIError("Shopify API request failed (network error)") from None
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
        body = self._transport(
            url, self.config.access_token or "", {"query": query, "variables": {"first": limit}},
            self.timeout,
        )
        errors = body.get("errors")
        if errors:
            # Error messages may contain user data; expose only a generic failure.
            raise ShopifyAPIError("Shopify GraphQL query returned errors")
        data = body.get("data")
        if not isinstance(data, dict):
            raise ShopifyAPIError("Shopify GraphQL response is missing data")
        collection = data.get("products") or data.get("orders")
        if not isinstance(collection, dict) or not isinstance(collection.get("edges"), list):
            raise ShopifyAPIError("Shopify GraphQL response has an unexpected collection shape")
        records: list[dict[str, Any]] = []
        for edge in collection["edges"]:
            node = edge.get("node") if isinstance(edge, dict) else None
            if isinstance(node, dict) and isinstance(node.get("id"), str):
                records.append(node)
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
