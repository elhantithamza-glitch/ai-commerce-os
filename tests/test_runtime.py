import pytest
from fastapi.testclient import TestClient

from app.api import runtime


def test_runtime_app_requires_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL must be configured"):
        runtime.create_runtime_app()


def test_runtime_app_wires_and_closes_postgres_pool(monkeypatch):
    events = []

    class FakePool:
        def __init__(self, *, conninfo, min_size, max_size, open):
            events.append(("init", conninfo, min_size, max_size, open))

        def connection(self):
            raise AssertionError("health route must not acquire a database connection")

        def open(self):
            events.append(("open",))

        def close(self):
            events.append(("close",))

    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/test")
    monkeypatch.setattr(runtime, "ConnectionPool", FakePool)

    app = runtime.create_runtime_app()
    assert events == [("init", "postgresql://example.invalid/test", 1, 5, False)]

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    assert events == [
        ("init", "postgresql://example.invalid/test", 1, 5, False),
        ("open",),
        ("close",),
    ]
