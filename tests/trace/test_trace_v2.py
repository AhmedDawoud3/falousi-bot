"""Focused unit and integration tests for Backend Trace v2 observability features."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import azure.functions as func
import httpx
import openai
import pytest
from helpers import NOW, Bot
from pydantic import BaseModel, Field

import function_app
from falousi import auth, trace
from falousi.agent.nodes import model as agent_model_node
from falousi.api import WebApi, trace_filters
from falousi.api.views import TRACE_SOURCES
from falousi.categories import taxonomy
from falousi.categories.line_classifier import classify_receipt_lines
from falousi.llm.refusal import ContentRefusedError
from falousi.llm.structured import parse_structured
from falousi.memory.graph import run_memory_graph
from falousi.trace.models import Trace

WEB_SECRET = "web-session-secret-v2-test"


class _SampleOut(BaseModel):
    value: int = Field(ge=1)


def test_nested_graph_node_timing_children_cost_and_error() -> None:
    with trace.capture("graph_test") as traced:
        with trace.graph_node("parent_node", {"step": 1}) as sp:
            time.sleep(0.005)
            with trace.step("llm_call", "model", input="hi") as child:
                trace.cost("gpt-test", 100, 25, 0.015)
                child.output = "ok"
            trace.decision("rule_check", {"x": 1}, {"hit": True}, matched=True)
            sp.output = {"done": True}

        with trace.graph_node("error_node", {"step": 2}) as err_sp:
            err_sp.error = "APIConnectionError"
            err_sp.output = {"status": "failed"}

    doc = traced.document()
    root_children = doc["root"]["children"]
    assert len(root_children) == 2

    parent = root_children[0]
    assert parent["kind"] == "graph_node"
    assert isinstance(parent["ms"], int) and parent["ms"] >= 0
    assert parent["fields"]["tokens_in"] == 100
    assert parent["fields"]["tokens_out"] == 25
    assert parent["fields"]["usd"] == pytest.approx(0.015)
    assert parent["fields"]["model"] == "gpt-test"
    assert [c["kind"] for c in parent["children"]] == ["model", "decision"]
    assert parent["children"][1]["fields"]["matched"] is True

    # No double-counting at trace root
    assert traced.usd == pytest.approx(0.015)

    errored = root_children[1]
    assert errored["error"] == "APIConnectionError"
    idx = traced.index()
    assert idx["status"] == "error"
    assert "APIConnectionError" in idx["errors"]


def test_cost_directly_inside_graph_node_not_double_counted() -> None:
    with trace.capture("direct_cost") as traced, trace.graph_node("solo", {}) as sp:
        trace.cost("gpt-solo", 40, 10, 0.004)
        sp.output = "ok"
    node = traced.document()["root"]["children"][0]
    assert node["fields"]["tokens_in"] == 40
    assert node["fields"]["tokens_out"] == 10
    assert node["fields"]["usd"] == pytest.approx(0.004)


def test_agent_model_node_sets_span_error_on_openai_error(store: Any) -> None:
    class _BoomResponses:
        def create(self, **_: Any) -> Any:
            raise openai.APITimeoutError(request=httpx.Request("POST", "https://x"))

    agent = SimpleNamespace(
        store=store,
        deployment="gpt-test",
        reasoning_effort="off",
        client=SimpleNamespace(responses=_BoomResponses()),
        _tell_cap_once=lambda _now: None,
    )
    state: Any = {
        "ctx": {"agent": agent, "now": NOW},
        "instructions": "be helpful",
        "history": [{"role": "user", "content": "hi"}],
        "schemas": [],
        "steps": 0,
        "max_steps": 3,
        "deadline": None,
        "execution": [],
    }
    with trace.capture("agent_err") as traced:
        out = agent_model_node.call_model(state)
    assert out["status"] == "failed"
    node = traced.document()["root"]["children"][0]
    assert node["name"] == "call_model"
    assert node["error"] == "APITimeoutError"


def test_worth_saving_keeps_graph_model_decision_and_respects_drop() -> None:
    for kind in ("http", "write", "graph", "model", "decision"):
        tr = Trace("web", "test", "")
        tr.root.children.append(trace.Span("s", kind, {}, 0))
        assert tr.worth_saving() is True
        tr.drop()
        assert tr.worth_saving() is False

    empty = Trace("web", "GET /health", "")
    assert empty.worth_saving() is False

    with_err = Trace("web", "boom", "")
    with_err.root.error = "RuntimeError"
    assert with_err.worth_saving() is True


def test_sms_source_filter_and_email_inbound_mapping(
    store: Any, traces: Any, monkeypatch: Any
) -> None:
    assert "sms" in TRACE_SOURCES
    where, _ = trace_filters({"source": "sms"})
    assert "source eq 'sms'" in where

    monkeypatch.setenv("WEB_SESSION_SECRET", WEB_SECRET)
    monkeypatch.setenv("WEB_BASE_URL", "https://x")
    monkeypatch.setenv("INBOUND_EMAIL_SECRET", "email-sec-123456")

    core = Bot(store).core

    def _read_email_traced(_subject: str, _body: str) -> Any:
        trace.decision("email_parse", matched=False)
        return SimpleNamespace(trades=[], balance=None, confidence="low", doc="other")

    web_api = WebApi(
        core,
        WEB_SECRET,
        "https://x",
        listen=lambda *_a: "",
        inbound_secret="email-sec-123456",
        read_email=_read_email_traced,
        traces=traces,
    )
    built = SimpleNamespace(
        web=web_api,
        core=core,
        agent=None,
        traces=traces,
    )
    monkeypatch.setattr(function_app, "deps", lambda: built)
    handler = function_app.web.build().get_user_function()

    req_thndr = func.HttpRequest(
        "POST",
        "/api/inbound/thndr",
        headers={"x-inbound-secret": "wrong-secret", "content-type": "application/json"},
        body=b"{}",
        route_params={"path": "api/inbound/thndr"},
        params={},
    )
    req_email = func.HttpRequest(
        "POST",
        "/api/inbound/email",
        headers={"x-inbound-secret": "email-sec-123456", "content-type": "application/json"},
        body=b"{}",
        route_params={"path": "api/inbound/email"},
        params={},
    )
    handler(req_thndr, SimpleNamespace(set=lambda _: None))
    handler(req_email, SimpleNamespace(set=lambda _: None))

    rows = list(traces.table.list_entities())
    assert len(rows) == 2
    assert {row["name"] for row in rows} == {
        "POST /api/inbound/thndr",
        "POST /api/inbound/email",
    }
    assert all(row["source"] == "email" for row in rows)


def test_system_writes_suppress_corrected_while_user_edits_mark_with_action_and_by(
    store: Any, traces: Any
) -> None:
    with trace.request(traces, "telegram", "log") as orig:
        store.add_transactions(
            [
                {
                    "RowKey": "tx-sys-1",
                    "id": "tx-sys-1",
                    "date": "2026-06-01",
                    "time": "10:00",
                    "amount_pt": 5000,
                    "my_share_pt": 5000,
                    "kind": "free",
                    "note": "coffee",
                    "category": "",
                    "category_source": "",
                    "deleted": False,
                }
            ]
        )

    # Automated system write must NOT mark original trace as corrected
    with trace.request(traces, "job", "enrich") as job_tr:
        with trace.system_writes():
            store.merge("transactions", "tx-sys-1", {"category": "طعام"})
        assert not job_tr.marks

    # User edit MUST mark original trace with action="edit" and by=<trace_id>
    with trace.request(traces, "web", "PATCH /api/entries/tx-sys-1") as edit_tr:
        store.merge("transactions", "tx-sys-1", {"note": "espresso"})
    orig_row = traces.row(orig.id)
    assert "corrected" in orig_row.get("flags", "").split(",")
    corrections = json.loads(orig_row["corrections"])
    assert corrections[-1]["action"] == "edit"
    assert corrections[-1]["by"] == edit_tr.id

    # User delete MUST mark original trace with action="delete" and by=<trace_id>
    with trace.request(traces, "web", "DELETE /api/entries/tx-sys-1") as del_tr:
        store.delete("transactions", "tx-sys-1")
    orig_row_after_del = traces.row(orig.id)
    corrections = json.loads(orig_row_after_del["corrections"])
    assert corrections[-1]["action"] == "delete"
    assert corrections[-1]["by"] == del_tr.id


def test_sink_children_and_trace_detail_bidirectional_linking(store: Any, traces: Any) -> None:
    with trace.request(traces, "telegram", "voice") as parent_tr:
        trace.write("transactions", "tx-link-1", "create", {"amount_pt": 100})

    with trace.request(traces, "job", "enrich", parent=parent_tr.id) as child_tr:
        trace.write("transactions", "tx-link-1", "merge", {"category": "Coffee"})

    assert traces.children("not-a-valid-id") == []
    kids = traces.children(parent_tr.id)
    assert len(kids) == 1
    assert set(kids[0].keys()) == {
        "id",
        "name",
        "source",
        "ms",
        "usd",
        "errors",
        "created_utc",
        "status",
    }
    assert kids[0]["id"] == child_tr.id

    core = Bot(store).core
    api = WebApi(core, WEB_SECRET, "https://x", listen=lambda *_a: "", traces=traces)
    cookie = auth.session_cookie(WEB_SECRET, datetime.now(UTC)).split(";")[0]

    resp_parent = api.handle("GET", f"api/traces/{parent_tr.id}", {}, {"cookie": cookie}, b"", NOW)
    assert resp_parent.status == 200
    parent_body = json.loads(resp_parent.body)
    assert parent_body["trace"]["parent_summary"] is None
    assert [c["id"] for c in parent_body["trace"]["children"]] == [child_tr.id]

    resp_child = api.handle("GET", f"api/traces/{child_tr.id}", {}, {"cookie": cookie}, b"", NOW)
    assert resp_child.status == 200
    child_body = json.loads(resp_child.body)
    assert child_body["trace"]["parent_summary"]["id"] == parent_tr.id
    assert child_body["trace"]["children"] == []


def test_replay_endpoint_returns_diff_with_zero_db_writes(store: Any, traces: Any) -> None:
    cat_node = taxonomy.ensure_path(store, "طعام > قهوة", NOW)
    assert cat_node is not None
    store.merge(
        "memories",
        "mem-replay-1",
        {
            "label": "Starbucks Rule",
            "enabled": True,
            "priority": 100,
            "merchant_id": "starbucks",
            "set_note": "Starbucks Latte",
            "set_category_id": cat_node["id"],
            "set_category_name": cat_node["canonical"],
            "hits": 0,
        },
    )
    store.add_transactions(
        [
            {
                "RowKey": "tx-replay-1",
                "id": "tx-replay-1",
                "date": "2026-06-01",
                "time": "09:30",
                "amount_pt": 9500,
                "my_share_pt": 9500,
                "kind": "free",
                "note": "STARBUCKS CAIRO",
                "raw_note": "STARBUCKS CAIRO",
                "merchant": "Starbucks",
                "merchant_key": "starbucks",
                "category": "",
                "category_id": "",
                "category_source": "",
                "deleted": False,
            }
        ]
    )

    with trace.request(traces, "sms", "POST /api/inbound/sms") as sms_tr:
        trace.write("transactions", "tx-replay-1", "create", {"amount_pt": 9500})

    with trace.request(traces, "web", "GET /api/empty") as empty_tr:
        trace.decision("noop", matched=False)

    core = Bot(store).core
    api = WebApi(core, WEB_SECRET, "https://x", listen=lambda *_a: "", traces=traces)
    cookie = auth.session_cookie(WEB_SECRET, datetime.now(UTC)).split(";")[0]
    headers = {"cookie": cookie, "origin": "https://x", "content-type": "application/json"}

    # Replay linked transaction -> diff + graph spans + zero DB writes
    resp = api.handle("POST", f"api/traces/{sms_tr.id}/replay", {}, headers, b"{}", NOW)
    assert resp.status == 200
    data = json.loads(resp.body)
    assert data["ok"] is True
    assert data["entry_id"] == "tx-replay-1"
    diff_fields = {item["field"] for item in data["diff"]}
    assert "category" in diff_fields
    assert data["after"]["category"] == cat_node["canonical"]
    assert data["memory_graph"] is not None
    assert data["categorize_graph"] is not None
    assert data["memory_graph"]["kind"] == "graph"
    assert data["categorize_graph"]["kind"] == "graph"

    # Confirm zero DB writes happened during dry-run replay
    tx_after = store.get("transactions", "tx-replay-1")
    assert tx_after is not None
    assert tx_after["category"] == ""
    assert int(store.get("memories", "mem-replay-1")["hits"]) == 0

    # No transaction linked -> 400
    no_tx = api.handle("POST", f"api/traces/{empty_tr.id}/replay", {}, headers, b"{}", NOW)
    assert no_tx.status == 400

    # Missing trace -> 404
    missing = api.handle(
        "POST", "api/traces/9999999999999-0000abcd/replay", {}, headers, b"{}", NOW
    )
    assert missing.status == 404


def test_decisions_emitted_in_merchant_memory_and_line_classifier(store: Any) -> None:
    core = Bot(store).core
    cat_node = taxonomy.ensure_path(store, "بقالة > ألبان", NOW)
    assert cat_node is not None
    store.merge(
        "lessons",
        "item:milk",
        {
            "note": "milk",
            "was": "",
            "category": cat_node["canonical"],
            "kind": "free",
            "count": 2,
            "updated_utc": NOW.isoformat(),
        },
    )
    row = {
        "RowKey": "tx-dec-1",
        "note": "grocery",
        "merchant": "Metro",
        "merchant_key": "metro",
        "kind": "free",
        "amount_pt": 5000,
        "receipt": json.dumps(
            {
                "v": 2,
                "merchant": "Metro",
                "lines": [
                    {
                        "id": "l1",
                        "name": "milk",
                        "original": "milk",
                        "qty": 1,
                        "unit_pt": 5000,
                        "pt": 5000,
                    }
                ],
            }
        ),
    }

    with trace.capture("decisions") as traced:
        core.resolve_merchant("Metro", allow_llm=False)
        run_memory_graph(core, row, now=NOW, dry_run=True)
        classify_receipt_lines(core, row, now=NOW, dry_run=True)

    decision_names = {sp.name for sp in traced.spans() if sp.kind == "decision"}
    assert {"resolve_merchant", "memory_rule_match", "receipt_line_rule"} <= decision_names


def test_structured_llm_records_retry_and_refusal_spans() -> None:
    calls = 0

    def _parse_then_ok(**_k: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            _SampleOut.model_validate({"value": 0})
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(refusal=None, parsed=_SampleOut(value=5)))
            ],
            usage=None,
        )

    client_retry = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(parse=_parse_then_ok))
    )
    with trace.capture("retry_ok") as tr_ok:
        res = parse_structured(
            client_retry,
            "gpt-test",
            messages=[{"role": "user", "content": "x"}],
            response_format=_SampleOut,
            max_retries=1,
            subject="sample",
        )
    assert res == _SampleOut(value=5)
    assert tr_ok.index()["status"] == "ok"
    retry_spans = [sp for sp in tr_ok.spans() if sp.name == "llm_validation_retry"]
    assert len(retry_spans) == 1
    assert retry_spans[0].error is None

    def _parse_refused(**_k: Any) -> Any:
        raise ContentRefusedError("declined")

    client_ref = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(parse=_parse_refused))
    )
    with trace.capture("refused") as tr_ref:
        out = parse_structured(
            client_ref,
            "gpt-test",
            messages=[{"role": "user", "content": "x"}],
            response_format=_SampleOut,
            fallback=None,
            subject="sample",
        )
    assert out is None
    assert tr_ref.index()["status"] == "error"
    assert any(
        sp.name == "llm_refused" and sp.error == "ContentRefusedError" for sp in tr_ref.spans()
    )
