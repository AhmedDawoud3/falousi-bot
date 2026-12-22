"""Performance optimizations for Slice 21: lazy routes/chart, gzipped static files, dashboard cache, trace timing."""

import gzip
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import azure.functions as func
from helpers import NOW, Bot, add
from test_session import world  # noqa: F401
from test_trace import WEB_SECRET, saved
from test_trace import app as trace_app  # noqa: F401
from test_web import Client

import function_app
from falousi import auth, webapi

ROOT = Path(__file__).resolve().parent.parent


def _parse_server_timing(header):
    metrics = {}
    for part in (header or "").split(","):
        pieces = [item.strip() for item in part.split(";") if item.strip()]
        if not pieces:
            continue
        name = pieces[0]
        entry = {}
        for item in pieces[1:]:
            key, _, value = item.partition("=")
            entry[key.strip()] = value.strip().strip('"')
        metrics[name] = entry
    return metrics


def test_web_bundle_splits_lazy_screens_and_main_chunk_under_350kb():
    app_src = (ROOT / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
    home_src = (ROOT / "web" / "src" / "home" / "HomeScreen.tsx").read_text(encoding="utf-8")

    for lazy_screen in (
        "ChartsScreen",
        "PlannerScreen",
        "InvestmentsScreen",
        "TracesScreen",
        "ImportScreen",
        "ChatScreen",
    ):
        assert re.search(rf"lazy\(\s*\(\)\s*=>\s*import\([^)]*{lazy_screen}", app_src), (
            f"{lazy_screen} not lazy"
        )
    assert "<Suspense" in app_src
    assert 'from "@/home/HomeScreen"' in app_src or 'from "./home/HomeScreen"' in app_src
    assert re.search(r"lazy\(\s*\(\)\s*=>\s*import\([^)]*EntriesScreen", app_src)
    assert 'from "recharts"' not in home_src

    dist_assets = ROOT / "web" / "dist" / "assets"
    main_chunks = sorted(dist_assets.glob("index-*.js"))
    assert len(main_chunks) == 1
    assert main_chunks[0].stat().st_size < 350 * 1024

    chunk_names = [path.name for path in dist_assets.glob("*.js")]
    for expected in (
        "EntriesScreen",
        "ChartsScreen",
        "PlannerScreen",
        "InvestmentsScreen",
        "TracesScreen",
        "ImportScreen",
        "ChatScreen",
    ):
        assert any(name.startswith(f"{expected}-") for name in chunk_names), (
            f"missing lazy chunk for {expected}"
        )
    index_html = (ROOT / "web" / "dist" / "index.html").read_text(encoding="utf-8")
    assert "clerk-" not in index_html
    assert "charts-vendor-" not in index_html
    assert "xyflow-" not in index_html
    assert 'src="/boot.js"' in index_html


def test_static_assets_gzip_and_cache_control(store, tmp_path, monkeypatch):
    monkeypatch.setattr(webapi, "DIST", tmp_path)
    (tmp_path / "assets").mkdir()
    js_bytes = ("console.log('falousi-ledger-chunk');\n" * 200).encode("utf-8")
    woff2_bytes = bytes(range(256)) * 20
    html_bytes = b"<!doctype html><html><body><div>Falousi</div></body></html>"
    (tmp_path / "assets" / "app-abc123.js").write_bytes(js_bytes)
    (tmp_path / "assets" / "font-abc123.woff2").write_bytes(woff2_bytes)
    (tmp_path / "index.html").write_bytes(html_bytes)

    client = Client(store)

    gz = client.call(
        "GET",
        "/assets/app-abc123.js",
        headers={"accept-encoding": "gzip, deflate, br"},
        cookie=False,
    )
    assert gz.status == 200
    assert gz.headers["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in gz.headers["Vary"]
    assert gz.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert gzip.decompress(gz.body) == js_bytes
    assert len(gz.body) < len(js_bytes)

    gz_cached = client.call(
        "GET", "/assets/app-abc123.js", headers={"accept-encoding": "gzip"}, cookie=False
    )
    assert gz_cached.body == gz.body

    plain = client.call("GET", "/assets/app-abc123.js", headers={}, cookie=False)
    assert plain.status == 200
    assert "Content-Encoding" not in plain.headers
    assert "Accept-Encoding" in plain.headers["Vary"]
    assert plain.body == js_bytes

    font = client.call(
        "GET", "/assets/font-abc123.woff2", headers={"accept-encoding": "gzip"}, cookie=False
    )
    assert font.status == 200
    assert "Content-Encoding" not in font.headers
    assert font.body == woff2_bytes

    root_gz = client.call("GET", "/", headers={"accept-encoding": "gzip"}, cookie=False)
    assert root_gz.status == 200
    assert root_gz.headers["Content-Encoding"] == "gzip"
    assert root_gz.headers["Cache-Control"] == "no-cache"
    assert gzip.decompress(root_gz.body) == html_bytes

    missing_asset = client.call("GET", "/assets/missing-chunk.js", cookie=False)
    assert missing_asset.status == 404

    spa_route = client.call("GET", "/some-spa-route", cookie=False)
    assert spa_route.status == 200
    assert spa_route.body == html_bytes


def test_dashboard_cache_hit_miss_and_write_invalidation(store):
    bot = Bot(store)
    bot.say("قهوة بخمسين", add(50, "قهوة"))
    client = Client(store)

    first = client.call("GET", "/api/dashboard", at=NOW)
    assert first.status == 200
    first_timing = _parse_server_timing(first.headers.get("Server-Timing"))
    assert int(first_timing["store"]["desc"]) > 0

    second = client.call("GET", "/api/dashboard", at=NOW)
    assert second.status == 200
    assert json.loads(second.body) == json.loads(first.body)
    second_timing = _parse_server_timing(second.headers.get("Server-Timing"))
    assert int(second_timing["store"]["desc"]) == 0

    other_query = client.call("GET", "/api/dashboard", query={"basis": "gross"}, at=NOW)
    assert other_query.status == 200
    other_timing = _parse_server_timing(other_query.headers.get("Server-Timing"))
    assert int(other_timing["store"]["desc"]) > 0

    next_day = client.call("GET", "/api/dashboard", at=NOW + timedelta(days=1))
    assert next_day.status == 200
    assert int(_parse_server_timing(next_day.headers.get("Server-Timing"))["store"]["desc"]) > 0

    created = client.call(
        "POST", "/api/entries", data={"amount": 120, "note": "شاي", "kind": "free"}, at=NOW
    )
    assert created.status == 200

    after_write = client.call("GET", "/api/dashboard", at=NOW)
    assert after_write.status == 200
    after_timing = _parse_server_timing(after_write.headers.get("Server-Timing"))
    assert int(after_timing["store"]["desc"]) > 0
    assert json.loads(after_write.body)["summary"]["spend_pt"] == 17000


def test_trace_save_timing_in_server_timing_and_slow_offload(trace_app, traces, monkeypatch):  # noqa: F811
    queued = []

    def invoke_web(method, path, payload):
        queued.clear()
        headers = {
            "origin": "https://x",
            "content-type": "application/json",
            "cookie": auth.session_cookie(WEB_SECRET, datetime.now(UTC)).split(";")[0],
        }
        req = func.HttpRequest(
            method,
            f"/{path}",
            headers=headers,
            body=json.dumps(payload).encode(),
            route_params={"path": path},
            params={},
        )
        work = SimpleNamespace(set=lambda msg: queued.append(msg))
        return function_app.web.build().get_user_function()(req, work)

    sink = function_app.deps().traces
    fast_resp = invoke_web("POST", "api/message", {"id": "fast-1", "text": "قهوة بخمسين"})
    assert fast_resp.status_code == 200
    fast_timing = _parse_server_timing(fast_resp.headers.get("Server-Timing"))
    assert "trace" in fast_timing
    assert float(fast_timing["trace"]["dur"]) >= 0
    assert fast_timing["trace"]["desc"] == "queued"
    fast_jobs = [
        json.loads(msg)["save_trace"] for msg in queued if json.loads(msg).get("save_trace")
    ]
    assert len(fast_jobs) == 1
    function_app.answer_question.build().get_user_function()(
        func.QueueMessage(body=json.dumps({"save_trace": fast_jobs[0]}).encode("utf-8"))
    )
    assert sink.last_save_ms >= 0

    sync_calls = []
    orig_save = sink.save
    monkeypatch.setattr(
        sink, "save", lambda traced: sync_calls.append(traced.id) or orig_save(traced)
    )

    slow_resp = invoke_web("POST", "api/message", {"id": "slow-1", "text": "قهوة بخمسين"})
    assert slow_resp.status_code == 200
    assert sync_calls == []
    slow_timing = _parse_server_timing(slow_resp.headers.get("Server-Timing"))
    assert slow_timing["trace"]["desc"] == "queued"

    trace_jobs = [
        json.loads(msg)["save_trace"] for msg in queued if json.loads(msg).get("save_trace")
    ]
    assert len(trace_jobs) == 1
    assert WEB_SECRET not in json.dumps(trace_jobs[0], ensure_ascii=False)

    function_app.answer_question.build().get_user_function()(
        func.QueueMessage(body=json.dumps({"save_trace": trace_jobs[0]}).encode("utf-8"))
    )
    rows, blobs = saved(sink)
    assert len(rows) == 2
    assert any(
        row["RowKey"] == trace_jobs[0]["index"]["RowKey"] and f"{row['RowKey']}/trace.json" in blobs
        for row in rows
    )
