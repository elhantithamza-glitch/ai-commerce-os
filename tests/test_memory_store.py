from datetime import timedelta

import pytest

from app.memory import SQLiteMemoryStore


def test_memory_round_trip_and_update(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "memory.sqlite3")
    first = store.set("user-a", "preferences", "language", {"value": "ar"})
    assert first.value == {"value": "ar"}
    second = store.set("user-a", "preferences", "language", {"value": "fr"})
    assert second.created_at == first.created_at
    assert store.get("user-a", "preferences", "language").value == {"value": "fr"}


def test_memory_isolated_between_users_and_namespaces(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "memory.sqlite3")
    store.set("user-a", "project", "status", "active")
    assert store.get("user-b", "project", "status") is None
    assert store.get("user-a", "private", "status") is None


def test_memory_persists_across_store_instances(tmp_path):
    path = tmp_path / "memory.sqlite3"
    SQLiteMemoryStore(path).set("owner", "project", "repo", "ai-commerce-os")
    assert SQLiteMemoryStore(path).get("owner", "project", "repo").value == "ai-commerce-os"


def test_expired_memory_is_not_returned(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "memory.sqlite3")
    store.set("owner", "temporary", "token_hint", "short-lived", ttl=timedelta(milliseconds=1))
    import time
    time.sleep(0.01)
    assert store.get("owner", "temporary", "token_hint") is None


def test_delete_and_list(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "memory.sqlite3")
    store.set("owner", "notes", "a", 1)
    store.set("owner", "notes", "b", 2)
    assert [item.key for item in store.list("owner", "notes")] == ["b", "a"]
    assert store.delete("owner", "notes", "a") is True
    assert store.delete("owner", "notes", "a") is False


def test_rejects_invalid_inputs(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(ValueError):
        store.set("owner", "notes", "bad", object())
    with pytest.raises(ValueError):
        store.set("owner", "notes", "bad", "value", ttl=timedelta(seconds=0))
    with pytest.raises(ValueError):
        store.list("owner", "notes", limit=0)
