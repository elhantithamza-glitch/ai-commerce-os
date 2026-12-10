"""Runtime registration of supported commerce connector adapters."""
from __future__ import annotations

from app.connectors.registry import ConnectorRegistry
from app.integrations.shopify import ShopifyConfig, ShopifyConnector


def build_connector_registry() -> ConnectorRegistry:
    """Register Shopify even when unconfigured so status is visible to the control plane.

    READY means credentials and the approved read scopes are present; it does not
    prove that the live store accepted the credentials. No network request is made.
    """
    registry = ConnectorRegistry()
    registry.register(ShopifyConnector(ShopifyConfig.from_env()))
    return registry
