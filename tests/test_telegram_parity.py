"""Slice 14: Telegram parity for merchants, spoken receipts, estimated totals, time, and SPEC template parity."""

import json
from pathlib import Path

import httpx
from helpers import NOW, Bot, item, result

from falousi import telegram
from falousi.capture.parser import SpokenLine
from falousi.domain import messages, policy
from falousi.telegram import Telegram


class _Tg:
    def __init__(self):
        self.sent = []

    def call(self, method, **params):
        self.sent.append((method, params))
        return {"message_id": 100 + len(self.sent)}

    def download(self, file_id):
        return b"ogg-audio"


def test_telegram_voice_and_text_parity_for_merchants_estimated_time_and_ambiguity(store):
    store.put(
        "merchants",
        "كارفورالمعادي",
        {
            "name": "كارفور المعادي",
            "aliases": json.dumps(["كارفور المعادي"], ensure_ascii=False),
            "store_type": "سوبرماركت",
            "category": "أكل › بقالة",
            "count": 3,
            "last_date": "2026-10-10",
        },
    )
    store.put(
        "prices",
        f"{policy.table_key('لبن')}|_",
        {
            "item": "لبن",
            "item_key": policy.table_key("لبن"),
            "merchant": "",
            "merchant_key": "_",
            "unit_pt": 5000,
            "median_pt": 5000,
            "count": 2,
            "last_date": "2026-10-10",
            "source": "owner",
            "history": json.dumps({"2026-10-10": 5000}),
        },
    )
    bot = Bot(store)
    tg = _Tg()

    # 1. Voice matched merchant + estimated total + explicit time -> SAVED_MERCHANT_ESTIMATED + undo button + time saved
    bot.scripted = result(
        items=[
            item(None, "لبن")
            | {
                "merchant": "كارفور المعادي",
                "lines": [SpokenLine(name="لبن", qty=2, amount=None)],
            }
        ],
    ).model_copy(update={"time": "17:45"})
    telegram.handle_update(
        {
            "message": {
                "message_id": 201,
                "chat": {"id": 7},
                "voice": {"file_id": "v1", "duration": 3},
            }
        },
        bot.core,
        tg,
        lambda raw: "لبن من كارفور المعادي الساعة 5:45",
        7,
        NOW,
    )
    msg1 = [p for m, p in tg.sent if m == "sendMessage"][-1]
    assert "سجلت حوالي 100 – كارفور المعادي" in msg1["text"]
    assert msg1.get("reply_markup")
    saved_v1 = next(
        r for r in store.rows("transactions", "deleted eq false") if r.get("message_id") == "201"
    )
    assert saved_v1["time"] == "17:45"
    assert saved_v1["estimated"] is True

    # 2. Estimated total without matched merchant -> SAVED_ESTIMATED ("تمام. حوالي ...")
    bot.scripted = result(
        items=[item(None, "لبن") | {"lines": [SpokenLine(name="لبن", qty=1, amount=None)]}],
    )
    telegram.handle_update(
        {"message": {"message_id": 202, "chat": {"id": 7}, "text": "اشتريت لبن"}},
        bot.core,
        tg,
        None,
        7,
        NOW,
    )
    msg2 = [p for m, p in tg.sent if m == "sendMessage"][-1]
    assert msg2["text"].startswith("تمام. حوالي 50 ج على «لبن»")

    # 3. Ambiguous merchant -> ASK_MERCHANT ("قصدك ... ولا ...؟"), then choice resolves & saves SAVED_MERCHANT
    store.put(
        "merchants",
        "كارفورالتجمع",
        {
            "name": "كارفور التجمع",
            "aliases": json.dumps(["كارفور التجمع"], ensure_ascii=False),
            "store_type": "سوبرماركت",
            "category": "أكل › بقالة",
            "count": 2,
            "last_date": "2026-10-10",
        },
    )
    bot.scripted = result(items=[item(200, "طلبات من كارفور") | {"merchant": "كارفور"}])
    telegram.handle_update(
        {"message": {"message_id": 203, "chat": {"id": 7}, "text": "كارفور 200"}},
        bot.core,
        tg,
        None,
        7,
        NOW,
    )
    ask_msg = [p for m, p in tg.sent if m == "sendMessage"][-1]
    assert "قصدك" in ask_msg["text"]
    assert "كارفور المعادي" in ask_msg["text"] and "كارفور التجمع" in ask_msg["text"]
    first = (
        "كارفور التجمع" if ask_msg["text"].startswith("قصدك كارفور التجمع") else "كارفور المعادي"
    )

    telegram.handle_update(
        {"message": {"message_id": 204, "chat": {"id": 7}, "text": "1"}},
        bot.core,
        tg,
        None,
        7,
        NOW,
    )
    resolved_msg = [p for m, p in tg.sent if m == "sendMessage"][-1]
    assert f"سجلت 200 – {first}" in resolved_msg["text"]


def test_spec_documents_new_parser_fields_and_templates():
    spec = (Path(__file__).resolve().parent.parent / "SPEC.md").read_text(encoding="utf-8")
    for template in (
        messages.ASK_MERCHANT,
        messages.SAVED_MERCHANT.splitlines()[0],
        messages.SAVED_MERCHANT_ESTIMATED.splitlines()[0],
        messages.SAVED_ESTIMATED.splitlines()[0],
        messages.RECEIPT_MISMATCH,
    ):
        assert template in spec
    assert '"merchant"' in spec
    assert '"lines"' in spec
    assert '"time"' in spec


def test_telegram_download_retries_when_file_path_pending(monkeypatch):
    calls = {"getFile": 0}

    def handler(request):
        if request.url.path.endswith("/getFile"):
            calls["getFile"] += 1
            if calls["getFile"] == 1:
                return httpx.Response(
                    200, json={"ok": True, "result": {"file_id": "f1", "file_size": 100}}
                )
            return httpx.Response(
                200, json={"ok": True, "result": {"file_id": "f1", "file_path": "voice/f1.ogg"}}
            )
        if "/file/bot" in request.url.path:
            return httpx.Response(200, content=b"ogg-bytes")
        return httpx.Response(404)

    monkeypatch.setattr("time.sleep", lambda _s: None)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert Telegram("123:abc", client).download("f1") == b"ogg-bytes"
    assert calls["getFile"] == 2
