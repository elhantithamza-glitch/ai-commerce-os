"""Read-only Shopify Admin GraphQL integration."""
from app.integrations.shopify.config import ShopifyConfig
from app.integrations.shopify.connector import ShopifyConnector

__all__ = ["ShopifyConfig", "ShopifyConnector"]
