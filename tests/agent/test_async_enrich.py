"""Tests for Slice 4: instant save with background queue enrichment."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import azure.functions as func
import pytest

import function_app
from falousi import auth, parser
from falousi.core import Core, Settings
from falousi.storage.store import Store


def _setup_app(monkeypatch, service, *, parse_fn=None):
    queued = []
    secret = "test-secret"
    monkeypatch.setenv("WEB_SESSION_SECRET", secret)
    monkeypatch.setenv("WEB_BASE_URL", "https://x")
    monkeypatch.setenv("ALLOWED_CHAT_ID", "1")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "whsec")
    monkeypatch.setenv("FOUNDRY_BASE_URL", "https://example.invalid/openai/v1/")
    monkeypatch.setenv("FOUNDRY_API_KEY", "test-key")
    monkeypatch.setenv("PARSE_DEPLOYMENT", "gpt-parse")
    monkeypatch.setenv("ANALYSIS_DEPLOYMENT", "")

    store = Store(service)
    store.wipe()
    from falousi import webapi
    from falousi.telegram import Telegram

    parse = parse_fn or (lambda *_a, **_k: parser.UNKNOWN)
    core = Core(store, parse, Settings.from_env(), seed=False)
    web_api = webapi.WebApi(core, secret, "https://x", None)
    traces = SimpleNamespace(save=lambda *_a, **_k: None)
    deps = function_app.Deps(
        core=core,
        telegram=Telegram("123:abc"),
        listen=lambda *_a: "",
        chat_id=1,
        webhook_secret="whsec",
        web=web_api,
        agent=None,
        read_photo=None,
        traces=traces,
        read_sms=None,
    )
    function_app.deps.cache_clear()
    monkeypatch.setattr(function_app, "deps", lambda: deps)

    def call_web(method, path, payload=None):
        headers = {
            "origin": "https://x",
            "content-type": "application/json",
            "cookie": auth.session_cookie(secret, datetime.now(UTC)).split(";")[0],
        }
        body = json.dumps(payload).encode() if payload is not None else b""
        req = func.HttpRequest(
            method, f"/{path}", headers=headers, body=body, route_params={"path": path}, params={}
        )
        work = SimpleNamespace(set=queued.append)
        return function_app.web.build().get_user_function()(req, work)

    def run_queue(raw):
        msg = SimpleNamespace(get_body=lambda: raw.encode("utf-8"))
        function_app.answer_question.build().get_user_function()(msg)

    return deps, queued, call_web, run_queue


@pytest.fixture
def env(monkeypatch, service):
    return _setup_app(monkeypatch, service)


def test_add_entry_and_message_return_entry_undo_and_queue_enrich(monkeypatch, service):
    enrich_calls = []

    def fake_parse(text, **_labels):
        return parser.ParseResult.model_validate(
            {
                "intent": "add",
                "confidence": "high",
                "account": None,
                "to_account": None,
                "trade": None,
                "date_offset_days": 0,
                "items": [
                    {"amount": 50, "note": "قهوة", "kind": "free", "category": "", "goal": None}
                ],
            }
        )

    deps, queued, call_web, run_queue = _setup_app(monkeypatch, service, parse_fn=fake_parse)
    monkeypatch.setattr(
        deps.core, "enrich_entry", lambda key, now: enrich_calls.append(key) or {"updated": True}
    )

    # Form save without category saves immediately with category_source == "" and queues enrich.
    res = call_web("POST", "api/entries", {"amount": 35, "note": "فطار", "kind": "free"})
    assert res.status_code == 200
    body = json.loads(res.get_body())
    assert body["entry"]["note"] == "فطار"
    assert body["entry"]["category_source"] == ""
    assert body["undo"]["run_id"]
    assert enrich_calls == []
    assert len(queued) == 1
    job = json.loads(queued[0])
    assert job["job"] == "enrich"
    assert job["row"] == body["entry"]["id"]

    # Get single entry endpoint returns the saved row.
    get_res = call_web("GET", f"api/entries/{body['entry']['id']}")
    assert get_res.status_code == 200
    assert json.loads(get_res.get_body())["entry"]["id"] == body["entry"]["id"]

    # Quick-capture text save also returns entry + undo + queues enrich before running it.
    msg_res = call_web("POST", "api/message", {"id": "m-quick-1", "text": "قهوة 50"})
    assert msg_res.status_code == 200
    msg_body = json.loads(msg_res.get_body())
    assert msg_body["entry"]["note"] == "قهوة"
    assert msg_body["entry"]["category_source"] == ""
    assert msg_body["undo"]["run_id"]
    assert enrich_calls == []
    msg_job = json.loads(queued[1])
    assert msg_job["job"] == "enrich"
    assert msg_job["row"] == msg_body["entry"]["id"]

    # Web undo deletes the entry without requiring agent to be configured.
    undo_res = call_web("POST", f"api/runs/{msg_body['undo']['run_id']}/undo")
    assert undo_res.status_code == 200
    assert json.loads(undo_res.get_body())["undone"] >= 1
    assert deps.core.store.get("transactions", msg_body["entry"]["id"]) is None

    # Running queue executes enrich for the form entry.
    run_queue(queued[0])
    assert enrich_calls == [body["entry"]["id"]]


def test_enrich_never_overwrites_owner_category(monkeypatch, service):
    deps, queued, call_web, run_queue = _setup_app(monkeypatch, service)
    monkeypatch.setattr(deps.core, "suggest_category", lambda _row: "مواصلات")

    res = call_web(
        "POST",
        "api/entries",
        {"amount": 40, "note": "بن", "kind": "free", "category": "أكل › قهوة"},
    )
    assert res.status_code == 200
    assert queued == []
    body = json.loads(res.get_body())
    assert body["entry"]["category"] == "أكل › قهوة"
    assert body["entry"]["category_source"] == "owner"

    # Even if an enrich job arrives for this row, owner choice stays untouched.
    run_queue(json.dumps({"job": "enrich", "row": body["entry"]["id"]}))
    saved = deps.core.store.get("transactions", body["entry"]["id"])
    assert saved["category"] == "أكل › قهوة"
    assert saved["category_source"] == "owner"


def test_enrich_is_idempotent(monkeypatch, service):
    calls = []
    deps, queued, call_web, run_queue = _setup_app(monkeypatch, service)

    def suggest(row):
        calls.append(row["RowKey"])
        return "أكل › قهوة"

    monkeypatch.setattr(deps.core, "suggest_category", suggest)

    res = call_web("POST", "api/entries", {"amount": 50, "note": "لاتيه", "kind": "free"})
    row_id = json.loads(res.get_body())["entry"]["id"]
    payload = queued[0]

    run_queue(payload)
    first = dict(deps.core.store.get("transactions", row_id))
    assert first["category"] == "أكل › قهوة"
    assert first["category_source"] == "ai"
    assert len(calls) == 1

    # Second queue delivery on the same row is a no-op and does not re-call suggest_category.
    run_queue(payload)
    second = dict(deps.core.store.get("transactions", row_id))
    assert second["category"] == first["category"]
    assert second["category_source"] == first["category_source"]
    assert len(calls) == 1


def test_enrich_missing_or_deleted_row_is_noop(monkeypatch, service):
    deps, _queued, _call_web, run_queue = _setup_app(monkeypatch, service)
    calls = []
    monkeypatch.setattr(
        deps.core, "suggest_category", lambda row: calls.append(row["RowKey"]) or "أكل"
    )
    run_queue(json.dumps({"job": "enrich", "row": "missing-key"}))
    assert calls == []
