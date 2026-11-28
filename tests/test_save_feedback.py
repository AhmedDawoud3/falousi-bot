"""Slice 13: Save feedback payload (`entry`, `undo`, `understood`) and structured pending questions."""

import json

from helpers import add, item, result
from test_receipts import receipt
from test_web import BASE, PASSWORD, SECRET, Client

from falousi import auth, webapi
from falousi.capture.parser import UNKNOWN, SpokenLine
from falousi.capture.readers import ReceiptLine


def _web_with_screenshot(store, shot_result):
    client = Client(store)
    client.api = webapi.WebApi(
        client.bot.core,
        SECRET,
        BASE,
        lambda audio, content_type: client.heard,
        read_screenshot=lambda body, media_type: shot_result,
        password_hash=auth.hash_password(PASSWORD),
    )
    return client


def test_all_four_save_endpoints_return_entry_undo_and_understood(store):
    # 1. Form entry
    client = Client(store)
    form_res = client.post(
        "entries",
        {"amount": 400, "note": "دلتا", "kind": "free", "account": "cash", "time": "14:20"},
    )
    assert form_res["entry"]["amount_pt"] == 40000
    assert form_res["undo"]["run_id"]
    assert form_res["undo"]["changes"] == 1
    assert form_res["understood"] == {
        "amount_pt": 40000,
        "merchant": "",
        "items": [],
        "time": "14:20",
        "account": "cash",
        "account_name": "فلوس",
        "note": "دلتا",
    }

    # 2. Quick capture text (spoken receipt with merchant & items)
    store.put(
        "merchants",
        "دلتا",
        {
            "name": "سوبر ماركت دلتا",
            "aliases": json.dumps(["دلتا"], ensure_ascii=False),
            "store_type": "بقالة",
            "category": "أكل › بقالة",
            "count": 2,
            "last_date": "2026-10-10",
        },
    )
    client.bot.scripted = result(
        items=[
            item(120, "مشتريات")
            | {
                "merchant": "دلتا",
                "lines": [
                    SpokenLine(name="لبن", qty=1, amount=50),
                    SpokenLine(name="عيش", qty=1, amount=70),
                ],
            }
        ],
    )
    msg_res = client.post("message", {"id": "m1", "text": "اشتريت لبن 50 وعيش 70 من دلتا بـ 120"})
    assert msg_res["entry"]["id"]
    assert msg_res["undo"]["run_id"]
    assert msg_res["understood"]["amount_pt"] == 12000
    assert msg_res["understood"]["merchant"] == "سوبر ماركت دلتا"
    assert msg_res["understood"]["items"] == ["لبن", "عيش"]
    assert msg_res["understood"]["time"]
    assert msg_res["understood"]["account"] == "cash"
    assert msg_res["understood"]["account_name"] == "فلوس"

    # 3. Quick capture voice
    client.heard = "قهوة بخمسين"
    client.bot.scripted = add(50, "قهوة")
    voice_call = client.call(
        "POST",
        "/api/voice",
        raw=b"RIFFdemo",
        headers={"x-message-id": "v1", "x-seconds": "2", "content-type": "audio/wav"},
    )
    assert voice_call.status == 200
    voice_res = json.loads(voice_call.body)
    assert voice_res["entry"]["amount_pt"] == 5000
    assert voice_res["undo"]["run_id"]
    assert voice_res["understood"]["amount_pt"] == 5000
    assert voice_res["understood"]["note"] == "قهوة"
    assert voice_res["understood"]["account_name"] == "فلوس"

    # 4. Screenshot photo receipt
    shot = receipt(
        receipt_amount=200,
        receipt_note="جورميه",
        receipt_merchant="جورميه مصر",
        receipt_store_type="بقالة",
        receipt_time="18:10",
        receipt_lines=[ReceiptLine(name="جبنة", amount=120), ReceiptLine(name="زيتون", amount=80)],
        receipt_vat=0,
        receipt_service=0,
        receipt_category="أكل › بقالة",
    )
    shot_client = _web_with_screenshot(store, shot)
    shot_call = shot_client.call(
        "POST",
        "/api/screenshot",
        raw=b"\xff\xd8\xffdemo",
        headers={"x-message-id": "s1", "content-type": "image/jpeg"},
    )
    assert shot_call.status == 200
    shot_res = json.loads(shot_call.body)
    assert shot_res["entry"]["id"]
    assert shot_res["undo"]["run_id"]
    assert shot_res["understood"]["amount_pt"] == 20000
    assert shot_res["understood"]["merchant"] == "جورميه مصر"
    assert shot_res["understood"]["items"] == ["جبنة", "زيتون"]
    assert shot_res["understood"]["time"] == "18:10"
    assert shot_res["understood"]["account_name"] == "فلوس"


def test_question_responses_expose_structured_buttons_not_dead_ends(store):
    client = Client(store)

    # 1. Ambiguous merchant -> structured merchant choices
    store.put(
        "merchants",
        "دلتاالمعادي",
        {
            "name": "دلتا المعادي",
            "aliases": "[]",
            "store_type": "بقالة",
            "category": "أكل",
            "count": 2,
            "last_date": "2026-10-10",
        },
    )
    store.put(
        "merchants",
        "دلتاالتجمع",
        {
            "name": "دلتا التجمع",
            "aliases": "[]",
            "store_type": "بقالة",
            "category": "أكل",
            "count": 2,
            "last_date": "2026-10-10",
        },
    )
    client.bot.scripted = result(items=[item(150, "طلب من دلتا") | {"merchant": "دلتا"}])
    amb_res = client.post("message", {"id": "q1", "text": "دلتا 150"})
    assert set(amb_res["choices"]) == {"دلتا المعادي", "دلتا التجمع"}
    assert amb_res["question"]["type"] == "merchant"
    assert set(amb_res["question"]["choices"]) == {"دلتا المعادي", "دلتا التجمع"}
    assert amb_res["question"]["has_pending"] is True
    assert client.get("home")["pending_type"] == "merchant"

    # Clear pending via "لا" button
    cancel_res = client.post("message", {"id": "q1c", "text": "لا"})
    assert not client.get("home")["pending"]
    assert cancel_res["reply"]

    # 2a. Missing amount with no parsed items (NO_AMOUNT) -> structured amount question preserving seed text
    client.bot.scripted = UNKNOWN.model_copy(update={"intent": "add"})
    no_amt = client.post("message", {"id": "q2", "text": "اشتريت من دلتا"})
    assert no_amt["question"]["type"] == "amount"
    assert no_amt["question"]["has_pending"] is False
    assert no_amt["question"]["seed"] == "اشتريت من دلتا"

    # 2b. Missing amount on pending spoken item (amount=None) -> pending amount question
    client.bot.scripted = result(
        items=[item(None, "لبن") | {"lines": [SpokenLine(name="لبن", qty=1, amount=None)]}],
    )
    miss_res = client.post("message", {"id": "q3", "text": "اشتريت لبن"})
    assert miss_res["question"]["type"] == "amount"
    assert miss_res["question"]["has_pending"] is True
    assert client.get("home")["pending_type"] == "amount"

    # Resolve missing amount directly
    client.bot.scripted = add(65, "")
    resolved = client.post("message", {"id": "q4", "text": "65"})
    assert resolved["entry"]["amount_pt"] == 6500
    assert resolved["understood"]["amount_pt"] == 6500

    # 3. Confirmation question (>= confirm threshold) -> confirm type
    client.bot.scripted = add(2500, "تذكرة")
    conf_res = client.post("message", {"id": "q5", "text": "تذكرة 2500"})
    assert conf_res["question"]["type"] == "confirm"
    assert conf_res["question"]["has_pending"] is True
    assert client.get("home")["pending_type"] == "confirm"
