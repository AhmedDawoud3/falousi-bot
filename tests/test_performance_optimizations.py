"""Regression tests for speed, caching, ETag/304, gzip, parallel fan-out, and cache isolation."""

from __future__ import annotations

import gzip
import json
import re
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from types import SimpleNamespace

import azure.functions as func
from helpers import NOW, Bot, add
from test_web import Client

import function_app
from falousi import api as webapi
from falousi.api import auth, static_files
from falousi.storage import parallel, tables
from falousi.storage.store import Store
from falousi.storage.users import UserDirectory


def test_static_fast_path_bypasses_deps(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    monkeypatch.setattr(webapi, "DIST", tmp_path)

    def boom():
        raise AssertionError("deps() must not be called for static GET")

    monkeypatch.setattr(function_app, "deps", boom)
    req = func.HttpRequest(
        "GET",
        "/",
        body=b"",
        route_params={"path": ""},
        headers={"accept-encoding": "gzip"},
    )
    resp = function_app.web.build().get_user_function()(req, SimpleNamespace(set=lambda _: None))
    assert resp.status_code == 200
    assert "ETag" in resp.headers
    assert "Server-Timing" in resp.headers
    assert "Content-Security-Policy" in resp.headers

    etag = resp.headers["ETag"]
    req_304 = func.HttpRequest(
        "GET", "/", body=b"", route_params={"path": ""}, headers={"if-none-match": etag}
    )
    resp_304 = function_app.web.build().get_user_function()(
        req_304, SimpleNamespace(set=lambda _: None)
    )
    assert resp_304.status_code == 304
    assert resp_304.get_body() == b""
    assert resp_304.headers["ETag"] == etag


def test_etag_matching_variants():
    assert static_files._etag_matches({"if-none-match": '"abc123"'}, '"abc123"')
    assert static_files._etag_matches({"If-None-Match": 'W/"abc123"'}, '"abc123"')
    assert static_files._etag_matches({"if-none-match": '"other", W/"abc123"'}, 'W/"abc123"')
    assert static_files._etag_matches({"if-none-match": "*"}, '"abc123"')
    assert not static_files._etag_matches({"if-none-match": '"nope"'}, '"abc123"')
    assert not static_files._etag_matches({}, '"abc123"')


def test_json_gzip_and_etag_304_on_api(store):
    client = Client(store)
    for i in range(15):
        created = client.call(
            "POST",
            "/api/entries",
            data={"amount": 50 + i, "note": f"قهوة رقم {i}", "kind": "free"},
            at=NOW,
        )
        assert created.status == 200

    plain = client.call("GET", "/api/entries", query={"month": "all"}, headers={}, at=NOW)
    assert plain.status == 200
    assert "Content-Encoding" not in plain.headers
    assert plain.headers.get("ETag", "").startswith('W/"')
    assert "Accept-Encoding" in plain.headers.get("Vary", "")
    payload_plain = json.loads(plain.body)
    assert len(payload_plain["entries"]) == 15

    gz = client.call(
        "GET", "/api/entries", query={"month": "all"}, headers={"accept-encoding": "gzip"}, at=NOW
    )
    assert gz.status == 200
    assert gz.headers.get("Content-Encoding") == "gzip"
    assert len(gz.body) < len(plain.body)
    assert json.loads(gzip.decompress(gz.body)) == payload_plain

    r304 = client.call(
        "GET",
        "/api/entries",
        query={"month": "all"},
        headers={"accept-encoding": "gzip", "if-none-match": gz.headers["ETag"]},
        at=NOW,
    )
    assert r304.status == 304
    assert r304.body == b""
    assert r304.headers["ETag"] == gz.headers["ETag"]


def test_response_cache_strictly_isolates_users(store):
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    users = UserDirectory(store.service)
    owner = users.ensure_owner("owner@example.com", 111, now)
    alice = users.create_invite("alice@example.com", now)
    users.update_user(alice["id"], status="active", now=now)

    Bot(store).say("قهوة مالك", add(100, "قهوة مالك"))
    alice_store = store.for_user(alice["id"])
    Bot(alice_store).say("شاي اليس", add(25, "شاي اليس"))

    from falousi.api.request_scope import RequestScope, active_scope

    api = webapi.WebApi(
        Bot(store).core,
        "test-secret",
        "https://x",
        lambda *a, **k: None,
        users=users,
    )
    owner_scope = RequestScope(
        user=owner,
        store=store,
        core=Bot(store).core,
        agent=None,
        read_screenshot=None,
        read_sms=None,
        suggest_budget=None,
        notify=None,
    )
    alice_scope = RequestScope(
        user=alice,
        store=alice_store,
        core=Bot(alice_store).core,
        agent=None,
        read_screenshot=None,
        read_sms=None,
        suggest_budget=None,
        notify=None,
    )

    t1 = active_scope.set(owner_scope)
    try:
        r_owner = api._dispatch_route(owner["id"], "GET", "home", {}, {}, b"", now)
    finally:
        active_scope.reset(t1)

    t2 = active_scope.set(alice_scope)
    try:
        r_alice = api._dispatch_route(alice["id"], "GET", "home", {}, {}, b"", now)
    finally:
        active_scope.reset(t2)

    owner_notes = [e["note"] for e in json.loads(r_owner.body)["recent"]]
    alice_notes = [e["note"] for e in json.loads(r_alice.body)["recent"]]
    assert "قهوة مالك" in owner_notes and "شاي اليس" not in owner_notes
    assert "شاي اليس" in alice_notes and "قهوة مالك" not in alice_notes


def test_run_parallel_preserves_contextvars_and_reduces_wall_time():
    marker: ContextVar[str] = ContextVar("marker", default="none")
    token = marker.set("req-42")
    try:
        with tables.timing_reads() as counts:
            t0 = time.perf_counter()

            def work(val: str) -> str:
                time.sleep(0.04)
                tables.record_storage_read(10_000_000)
                return f"{marker.get()}:{val}"

            out = parallel.run_parallel({f"k{i}": (lambda v=str(i): work(v)) for i in range(4)})
            elapsed = time.perf_counter() - t0
        assert out == {f"k{i}": f"req-42:{i}" for i in range(4)}
        assert counts[0] == 4
        assert elapsed < 0.14  # 4 x 40ms ran concurrently, not 160ms+ serial
    finally:
        marker.reset(token)


def test_cached_rsa_key_invalid_and_repeat():
    auth._cached_rsa_key.cache_clear()
    assert auth._cached_rsa_key("") is None
    assert auth._cached_rsa_key("not-a-valid-pem") is None
    assert auth._cached_rsa_key.cache_info().currsize >= 1


def test_server_timing_includes_store_get_and_numbers_only(store):
    store.get("state", "does_not_exist")
    with tables.timing_reads() as counts:
        store.get("state", "does_not_exist")  # cache hit -> 0 RTTs
    assert counts[0] == 0

    client = Client(store)
    resp = client.call("GET", "/api/home", at=NOW)
    header = resp.headers.get("Server-Timing", "")
    assert re.fullmatch(r'[\w=".,; -]+', header)
    assert "total;dur=" in header and "store;desc=" in header


def test_store_for_user_reuses_cached_instance(store):
    assert isinstance(store, Store)
    s1 = store.for_user("usr_abc")
    s2 = store.for_user("usr_abc")
    assert s1 is s2
    assert s1 is not store
