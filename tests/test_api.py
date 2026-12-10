from fastapi.testclient import TestClient

from app.api.app import create_app
from app.connectors.registry import ConnectorRegistry
from app.connectors.types import ConnectorStatus


class ReadyConnector:
    platform = "shopify"
    status = ConnectorStatus.READY
    scopes = frozenset()


def test_health_is_public_and_returns_ok(monkeypatch):
    monkeypatch.delenv("AI_COMMERCE_API_TOKEN", raising=False)
    client = TestClient(create_app(ConnectorRegistry()))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_connector_status_requires_bearer_token(monkeypatch):
    monkeypatch.setenv("AI_COMMERCE_API_TOKEN", "test-secret")
    registry = ConnectorRegistry()
    registry.register(ReadyConnector())
    client = TestClient(create_app(registry))

    assert client.get("/v1/connectors").status_code == 401
    response = client.get(
        "/v1/connectors", headers={"Authorization": "Bearer test-secret"}
    )
    assert response.status_code == 200
    assert response.json() == {"connectors": {"shopify": {"status": "ready"}}}


def test_api_fails_closed_when_token_not_configured(monkeypatch):
    monkeypatch.delenv("AI_COMMERCE_API_TOKEN", raising=False)
    client = TestClient(create_app(ConnectorRegistry()))
    response = client.get(
        "/v1/connectors", headers={"Authorization": "Bearer anything"}
    )
    assert response.status_code == 503
