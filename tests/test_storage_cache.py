"""Unit tests for Commit 2 storage caches, versioning, and RTT instrumentation."""

from __future__ import annotations

import contextvars
import threading
from datetime import UTC, datetime
from typing import Any

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

from falousi.storage.friends import FriendDirectory
from falousi.storage.store import Store
from falousi.storage.tables import (
    DYNAMIC_CACHE_SECONDS,
    PARTITIONS,
    TABLE_CACHE_SECONDS,
    record_storage_read,
    table_ttl,
    timing_reads,
)
from falousi.storage.users import UserDirectory


class _Entity(dict):
    def __init__(self, data: dict[str, Any], etag: str = "e1") -> None:
        super().__init__(data)
        self.metadata = {"etag": etag}


class _FakeTable:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], _Entity] = {}
        self.gets = 0
        self.queries = 0
        self._etag = 0

    def _next_etag(self) -> str:
        self._etag += 1
        return f"e{self._etag}"

    def get_entity(self, pk: str, rk: str) -> _Entity:
        self.gets += 1
        ent = self.rows.get((pk, rk))
        if ent is None:
            raise ResourceNotFoundError("missing")
        return _Entity(dict(ent), etag=ent.metadata["etag"])

    def upsert_entity(self, entity: dict[str, Any], mode: str = "merge") -> None:
        key = (entity["PartitionKey"], entity["RowKey"])
        base = {} if mode == "replace" else dict(self.rows.get(key, {}))
        self.rows[key] = _Entity(base | entity, etag=self._next_etag())

    def create_entity(self, entity: dict[str, Any]) -> None:
        key = (entity["PartitionKey"], entity["RowKey"])
        if key in self.rows:
            raise ResourceExistsError("exists")
        self.rows[key] = _Entity(dict(entity), etag=self._next_etag())

    def update_entity(self, entity: dict[str, Any], mode: str = "merge", **_: Any) -> None:
        self.upsert_entity(entity, mode=mode)

    def delete_entity(self, pk: str, rk: str) -> None:
        if (pk, rk) not in self.rows:
            raise ResourceNotFoundError("missing")
        del self.rows[(pk, rk)]

    def submit_transaction(self, operations: list[tuple[Any, ...]]) -> None:
        for op in operations:
            if op[0] == "delete":
                self.delete_entity(op[1]["PartitionKey"], op[1]["RowKey"])

    def query_entities(self, query: str, **_: Any) -> list[_Entity]:
        self.queries += 1
        # Extract PartitionKey eq '...'
        marker = "PartitionKey eq '"
        start = query.find(marker) + len(marker)
        pk = query[start : query.find("'", start)]
        return [
            _Entity(dict(v), etag=v.metadata["etag"]) for (p, _), v in self.rows.items() if p == pk
        ]


class _FakeService:
    def __init__(self) -> None:
        self.clients: dict[str, _FakeTable] = {}

    def get_table_client(self, name: str) -> _FakeTable:
        return self.clients.setdefault(name, _FakeTable())

    def create_table_if_not_exists(self, name: str) -> None:
        self.clients.setdefault(name, _FakeTable())


def test_table_ttl_and_thread_safe_read_counter():
    assert table_ttl("accounts") == float(TABLE_CACHE_SECONDS)
    assert table_ttl("state") == DYNAMIC_CACHE_SECONDS
    assert table_ttl("transactions") == DYNAMIC_CACHE_SECONDS
    assert table_ttl("audit") == 0.0

    with timing_reads() as counts:
        threads = [
            threading.Thread(
                target=contextvars.copy_context().run,
                args=(lambda: [record_storage_read(10) for _ in range(50)],),
            )
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert counts[0] == 200
    assert counts[1] == 2000


def test_store_get_negative_cache_rows_filter_and_versions():
    svc = _FakeService()
    store = Store(svc)
    state = store.tables["state"]
    tx = store.tables["transactions"]

    with timing_reads() as counts:
        assert store.get("state", "pending") is None
        assert store.get("state", "pending") is None
        assert state.gets == 1
        assert counts[0] == 1

    store.merge("state", "config", {"budget_pt": 100})
    v_state_before = store.table_version("state")
    w_before = store._write_version
    assert store.get("state", "config")["budget_pt"] == 100
    got_copy = store.get("state", "config")
    assert state.gets == 2
    assert got_copy is not None
    got_copy["budget_pt"] = 999
    assert store.get("state", "config")["budget_pt"] == 100

    # Ephemeral state writes & claim() must NOT bump state version or _write_version
    assert store.claim("tg", 42) is True
    assert store.claim("tg", 42) is False
    store.merge("state", "ai-usage-2026-12", {"usd": 0.1})
    store.put("state", "msg-web-9", {"ok": True})
    assert store.table_version("state") == v_state_before
    assert store._write_version == w_before

    # Regular state write DOES bump version and bust cache
    store.merge("state", "config", {"budget_pt": 200})
    assert store.table_version("state")[0] == v_state_before[0] + 1
    assert store._write_version == w_before + 1
    assert store.get("state", "config")["budget_pt"] == 200

    # Cacheable vs uncacheable rows() filters
    store.rows("transactions", "deleted eq false")
    store.rows("transactions", "deleted eq false")
    assert tx.queries == 1
    store.rows("transactions", "RowKey lt '999' and deleted eq false")
    store.rows("transactions", "RowKey lt '999' and deleted eq false")
    assert tx.queries == 3

    # change() always reads fresh from Table Storage even when get cache holds stale data
    store.get("state", "counter")  # caches None
    state.upsert_entity({"PartitionKey": "s", "RowKey": "counter", "n": 5})
    assert store.get("state", "counter") is None  # still cached
    updated = store.change("state", "counter", lambda cur: {"n": cur.get("n", 0) + 1})
    assert updated == {"n": 6}
    assert store.get("state", "counter")["n"] == 6

    # bust_cache(None) bumps all table versions including untouched ones
    before_goals = store.table_version("goals")[0]
    store.bust_cache()
    assert store.table_version("goals")[0] == before_goals + 1
    assert set(store._table_versions) >= set(PARTITIONS)


def test_store_for_user_reuse_and_shared_merchants_cache():
    svc = _FakeService()
    owner = Store(svc)
    sara = owner.for_user("usr_sara")
    assert owner.for_user("usr_sara") is sara
    assert sara.for_user("owner") is owner

    merchants_tbl = owner.tables["merchants"]
    owner.merge("merchants", "m1", {"name": "Seoudi", "aliases": '["سعودي"]'})
    with timing_reads() as counts:
        first = owner.shared_merchants()
        second = sara.shared_merchants()
        assert len(first) == 1
        assert second == first
        assert merchants_tbl.queries == 2  # one pair of queries for both users
        assert counts[0] == 1

    owner.delete_shared_merchant("m1")
    owner.delete("merchants", "m1")
    assert sara.shared_merchants() == []

    # wipe clears child store caches without affecting owner store
    sara.merge("accounts", "a1", {"name": "Cash"})
    assert sara.get("accounts", "a1") is not None
    sara.wipe()
    assert sara.get("accounts", "a1") is None


def test_user_and_friend_directory_caches_and_invalidation():
    svc = _FakeService()
    users = UserDirectory(svc)
    now = datetime(2026, 12, 1, tzinfo=UTC)
    owner = users.ensure_owner("owner@example.com", allowed_chat_id=100, now=now)
    inv = users.create_invite("sara@example.com", now)
    users.claim_handle(inv["id"], "sara", "Sara", now)

    tbl = svc.get_table_client("users")
    gets_before = tbl.gets
    with timing_reads() as counts:
        assert users.get(inv["id"]) is not None
        assert users.get(inv["id"]) is not None
        assert users.by_email("missing@example.com") is None
        assert users.by_email("missing@example.com") is None
        assert tbl.gets == gets_before + 2
        assert counts[0] == 2

    users.update_user(inv["id"], status="active", now=now)
    assert users.get(inv["id"])["status"] == "active"

    # list_users records RTT
    with timing_reads() as counts:
        listed = users.list_users()
        assert len(listed) == 2
        assert counts[0] == 1

    friends = FriendDirectory(svc)
    assert friends.connect_friends(owner["id"], inv["id"], users, now) is True
    ftbl = svc.get_table_client("friends")
    fqueries_before = ftbl.queries
    with timing_reads() as counts:
        assert len(friends.list_friends(owner["id"], users)) == 1
        assert len(friends.list_friends(owner["id"], users)) == 1
        assert ftbl.queries == fqueries_before + 1
        assert counts[0] == 1

    friends.remove_friend(owner["id"], inv["id"])
    assert friends.list_friends(owner["id"], users) == []
