"""Read-only Gumroad API v2 integration."""
from app.integrations.gumroad.config import GumroadConfig
from app.integrations.gumroad.connector import GumroadAPIError, GumroadConnector

__all__ = ["GumroadAPIError", "GumroadConfig", "GumroadConnector"]
