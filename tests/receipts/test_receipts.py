"""Receipts: a clear one saves as the owner's own spending with its lines kept for a split; an unclear one asks; one a
bank SMS already logged goes onto that entry; a photo's caption goes to the chat; the chat knows the latest receipt."""

import json
from datetime import date, timedelta

from helpers import NOW, Bot
from test_agent import Model
from test_thndr import shot

from falousi import readers, telegram, tools, webapi
from falousi.agent import Agent
from falousi.capture.readers import ReceiptLine, ScreenshotResult, SmsResult
from falousi.domain import policy

LINES = [
    ReceiptLine(name="برجر", amount=300),
    ReceiptLine(name="بيتزا", amount=500),
    ReceiptLine(name="خصم", amount=-100),
]


def receipt(**fields):
    base = {
        "doc_type": "receipt",
        "receipt_amount": 875.6,
        "receipt_note": "مطعم الحسين",
        "receipt_date": None,
        "receipt_lines": LINES,
        "receipt_vat": 98.0,
        "receipt_service": 77.6,
        "receipt_category": "أكل › مطاعم",
    }
    return shot(**(base | fields))


def test_a_clear_receipt_saves_as_mine_with_its_lines(store):
    bot = Bot(store)
    reply = bot.core.handle_screenshot(receipt(), "telegram", "p1", NOW)
    assert reply.startswith("تمام. 875.6 ج على «مطعم الحسين»") and "قولي مين" in reply
    [row] = bot.saved()
    assert (row["amount_pt"], row["my_share_pt"], row["category"], row["source"]) == (
        87560,
        87560,
        "أكل › مطاعم",
        "screenshot",
    )
    kept = json.loads(row["receipt"])
    assert kept == {
        "merchant": "مطعم الحسين",
        "lines": [
            {"name": "برجر", "pt": 30000},
            {"name": "بيتزا", "pt": 50000},
            {"name": "خصم", "pt": -10000},
        ],
        "vat_pt": 9800,
        "service_pt": 7760,
        "total_pt": 87560,
    }
    assert store.get("state", "last-receipt")["row"] == row["RowKey"]


def test_lines_that_do_not_make_the_total_ask_first(store):
    bot = Bot(store)
    reply = bot.core.handle_screenshot(receipt(receipt_amount=1200), "telegram", "p1", NOW)
    assert "صح؟" in reply and not bot.saved()
    bot.say("أيوه")
    [row] = bot.saved()
    assert (
        json.loads(row["receipt"])["total_pt"] == 120000
    )  # kept for a split, even though the lines are unsure


def test_an_unclear_receipt_asks_first(store):
    bot = Bot(store)
    assert "صح؟" in bot.core.handle_screenshot(receipt(confidence="medium"), "telegram", "p1", NOW)
    assert not bot.saved()


def test_a_receipt_for_a_payment_a_bank_sms_logged_goes_onto_that_entry(store):
    bot = Bot(store)
    sms = SmsResult(
        kind="money",
        direction="spend",
        amount=875.6,
        merchant="CIB POS 4411",
        account=None,
        to_account=None,
        category=None,
        day=None,
        month=None,
        year=None,
        balance=None,
        confidence="high",
    )
    bot.core.handle_sms(sms, "CIB: EGP 875.60 at POS 4411", "telegram", 1, NOW)
    reply = bot.core.handle_screenshot(receipt(), "telegram", "p1", NOW + timedelta(minutes=3))
    assert "رسالة البنك" in reply
    [row] = bot.saved()
    assert (row["source"], row["note"], row["category"]) == ("sms", "مطعم الحسين", "أكل › مطاعم")
    assert json.loads(row["receipt"])["lines"][0]["name"] == "برجر"


def test_the_printed_date_is_used_when_it_is_a_recent_real_date():
    today = date(2026, 10, 15)
    assert policy.receipt_date("2026-10-13", today) == "2026-10-13"
    assert policy.receipt_date("2026-10-16", today) == "2026-10-15"  # the future
    assert policy.receipt_date("2025-01-01", today) == "2026-10-15"  # too old to be this receipt
    assert policy.receipt_date("13/10/2026", today) == "2026-10-15"
    assert policy.receipt_date(None, today) == "2026-10-15"


class FakeTelegram:
    def download(self, file_id):
        return b"jpeg"


def test_a_photo_caption_goes_to_the_chat_after_the_receipt_is_saved(store):
    bot = Bot(store)
    asked = []

    def on_ask(text):
        asked.append((text, len(bot.saved())))
        return "بشوف وأرد عليك."

    message = {
        "message_id": 5,
        "photo": [{"file_id": "a", "file_size": 10}],
        "caption": "عمر عليه البرجر وحولهم إنستاباي",
    }
    reply = telegram._route(
        message, bot.core, FakeTelegram(), None, NOW, on_ask, lambda image, kind: receipt()
    )
    assert asked == [
        ("عمر عليه البرجر وحولهم إنستاباي", 1)
    ]  # the receipt was saved before the chat reads the caption
    assert reply.text.endswith("بشوف وأرد عليك.")
    holdings = {"message_id": 6, "photo": [{"file_id": "b", "file_size": 10}], "caption": "ثاندر"}
    telegram._route(
        holdings, bot.core, FakeTelegram(), None, NOW, on_ask, lambda image, kind: shot()
    )
    assert len(asked) == 1  # only a receipt's caption is a split


def test_the_chat_knows_the_latest_receipt_for_ten_minutes(store):
    bot = Bot(store)
    bot.core.handle_screenshot(receipt(), "telegram", "p1", NOW)
    key = bot.saved()[0]["RowKey"]
    model = Model("تمام", "تمام")
    agent = Agent(bot.core, model, "parse", [].append)
    agent.chat("عمر عليه البرجر", NOW + timedelta(minutes=9), source="telegram")
    assert f"entry id {key}" in model.calls[0]["instructions"]
    agent.chat("وسارة؟", NOW + timedelta(minutes=11), source="telegram")
    assert "entry id" not in model.calls[1]["instructions"]


# Splitting through the chat: the agent picks the method, code works out every part


DINNER = [
    ReceiptLine(name="برجر", amount=300),
    ReceiptLine(name="بيتزا", amount=500),
    ReceiptLine(name="سلطة", amount=200),
]


def dinner(bot):
    bot.core.handle_screenshot(
        receipt(receipt_amount=1280, receipt_lines=DINNER, receipt_vat=140, receipt_service=140),
        "telegram",
        "p1",
        NOW,
    )
    return bot.saved()[0]


def split(entry_id, **fields):
    base = {
        "id": entry_id,
        "method": "items",
        "shares": [{"person": "عمر", "lines": [0], "amount": None}],
        "include_extras": True,
        "paid": None,
        "repaid": None,
        "reason": "طلب",
    }
    return ("SplitBill", base | fields)


def test_omar_had_the_burger_and_paid_me_back_on_instapay(store):
    bot = Bot(store)
    row = dinner(bot)
    model = Model(
        [split(row["RowKey"], repaid=[{"person": "عمر", "account": "InstaPay"}])],
        "عمر عليه 384 ورجعهم، وإنت عليك 896",
    )
    agent = Agent(bot.core, model, "parse", [].append)
    turn = agent.chat_turn(
        "عمر عليه البرجر وحولهم إنستاباي", NOW + timedelta(minutes=2), source="telegram"
    )
    result = json.loads(model.calls[-1]["input"][-1]["output"])
    assert result["your_part"] == "896" and result["people"][0] == {
        "name": "عمر",
        "part": "384",
        "paid_at_counter": "0",
        "owes_you": "384",
        "settled_through": "فلوس",
    }
    by_kind = {item["kind"]: item for item in bot.saved()}
    entry, back = by_kind["free"], by_kind["from_person"]
    assert (entry["amount_pt"], entry["my_share_pt"]) == (128000, 89600)
    assert (back["kind"], back["amount_pt"], back["group_id"]) == (
        "from_person",
        38400,
        entry["group_id"],
    )
    assert policy.person_balances(bot.saved())["عمر"] == 0  # he owed 384 and paid it
    assert turn["changes"] == 1 and turn["run_id"]
    agent.undo_run(turn["run_id"])
    [restored] = bot.saved()
    assert (restored["amount_pt"], restored["my_share_pt"], restored.get("shares", "")) == (
        128000,
        128000,
        "",
    )


def test_omar_paid_the_whole_bill_so_i_owe_him_my_part(store):
    bot = Bot(store)
    row = dinner(bot)
    paid = [{"person": "عمر", "amount": 1280}]
    model = Model([split(row["RowKey"], paid=paid)], "عمر دفع، وإنت عليك له 896")
    Agent(bot.core, model, "parse", [].append).chat(
        "عمر اللي دفع، وأنا عليا غير البرجر", NOW + timedelta(minutes=1)
    )
    [entry] = bot.saved()
    assert (entry["amount_pt"], entry["my_share_pt"]) == (0, 89600)
    assert policy.person_balances([entry])["عمر"] == -89600


def test_a_wrong_or_repeated_split_changes_nothing(store):
    bot = Bot(store)
    row = dinner(bot)
    model = Model(
        [split(row["RowKey"], shares=[{"person": "عمر", "lines": [9], "amount": None}])],
        [split(row["RowKey"])],
        [split(row["RowKey"])],
        "تمام",
    )
    Agent(bot.core, model, "parse", [].append).chat("قسمها", NOW + timedelta(minutes=1))
    bad, good, again = [
        json.loads(item["output"])
        for item in model.calls[-1]["input"]
        if isinstance(item, dict) and item.get("type") == "function_call_output"
    ]
    assert bad["error"].startswith("That split doesn't fit") and good["ok"]
    assert again["error"].startswith("That entry is already shared")


def test_an_old_receipt_is_split_only_once_found_or_confirmed(store):
    bot = Bot(store)
    row = dinner(bot)
    model = Model([split(row["RowKey"])], "أنهي فاتورة؟")
    Agent(bot.core, model, "parse", [].append).chat(
        "عمر عليه البرجر بتاع الحد", NOW + timedelta(days=3)
    )
    assert json.loads(model.calls[-1]["input"][-1]["output"])["error"].startswith(
        "Ask the owner first"
    )
    assert not bot.saved()[0].get("shares")


def test_receipt_recognizes_known_item_and_falls_back_to_store_when_items_are_obscure(store):
    bot = Bot(store)
    # Coffee + unknown code X from a grocery store -> recognizes coffee in note & line metadata
    mixed = receipt(
        receipt_amount=200,
        receipt_note="سعودي",  # even when model only copies merchant name, policy lifts recognized item
        receipt_merchant="سعودي",
        receipt_store_type="بقالة وسوبرماركت",
        receipt_date="2026-10-13",
        receipt_time="21:15",
        receipt_payment="نقدي",
        receipt_lines=[
            ReceiptLine(name="NSCDF GLD 200G", amount=120, item="قهوة", quantity=1),
            ReceiptLine(name="X-88412", amount=80, item=None),
        ],
        receipt_vat=0,
        receipt_service=0,
        receipt_category="أكل › بقالة",
    )
    reply = bot.core.handle_screenshot(mixed, "telegram", "r-mix", NOW)
    assert "قهوة ومشتريات - سعودي" in reply
    row = bot.saved()[0]
    assert row["note"] == "قهوة ومشتريات - سعودي"
    assert row["date"] == "2026-10-13"
    assert row["account"] == "cash"
    kept = json.loads(row["receipt"])
    assert kept["merchant"] == "سعودي"
    assert kept["store_type"] == "بقالة وسوبرماركت"
    assert kept["time"] == "21:15"
    assert kept["payment"] == "نقدي"
    assert kept["lines"][0]["item"] == "قهوة" and kept["lines"][0]["qty"] == 1
    assert tools._receipt_view(row["receipt"])["store_type"] == "بقالة وسوبرماركت"
    assert webapi.entry_view(row)["receipt"]["merchant"] == "سعودي"

    # Unknown X & Y from a grocery store -> refers to grocery store context
    obscure = receipt(
        receipt_amount=150,
        receipt_note="سعودي",
        receipt_merchant="سعودي",
        receipt_store_type="بقالة",
        receipt_lines=[
            ReceiptLine(name="SKU-X11", amount=70),
            ReceiptLine(name="SKU-Y22", amount=80),
        ],
        receipt_vat=0,
        receipt_service=0,
        receipt_category="أكل › بقالة",
    )
    bot2 = Bot(store)
    reply2 = bot2.core.handle_screenshot(obscure, "telegram", "r-unk", NOW)
    assert "مشتريات بقالة - سعودي" in reply2


def test_read_screenshot_normalizes_egyptian_dates_arabic_numerals_and_delivery_math():
    from types import SimpleNamespace

    captured = {}

    class FakeCompletions:
        def parse(self, **kwargs):
            captured["kwargs"] = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(parsed=captured["parsed"]))],
                usage=None,
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))

    # Delivery receipt with Eastern Arabic numerals in DD/MM/YY date, PM time, delivery fee & promo discount
    captured["parsed"] = ScreenshotResult(
        doc_type="receipt",
        holdings=[],
        balance=None,
        receipt_amount=225,
        receipt_note="قهوة ومشتريات - بريدفاست",
        receipt_merchant="بريدفاست",
        receipt_store_type="بقالة وسوبرماركت",
        receipt_date="١٣/١٠/٢٦ ٢١:٣٠",
        receipt_time="٩:٣٠ م",
        receipt_lines=[
            ReceiptLine(name="LATTE", amount=120, item="قهوة"),
            ReceiptLine(name="ITEM X", amount=100, item=None),
        ],
        receipt_delivery=35,
        receipt_discount=30,
        receipt_payment="Visa ****4411",
        receipt_account="بنك",
        receipt_category="أكل › بقالة",
        confidence="high",
    )
    res = readers.read_screenshot(
        client,
        "vision",
        b"img",
        "image/jpeg",
        categories=["أكل › بقالة"],
        accounts=["كاش: cash", "بنك: bank"],
    )
    assert res.receipt_date == "2026-10-13"
    assert res.receipt_time == "21:30"
    assert readers.receipt_adds_up(res) is True
    assert captured["kwargs"]["reasoning_effort"] == "low"
    assert captured["kwargs"]["timeout"] == 60
    assert "بنك: bank" in captured["kwargs"]["messages"][0]["content"]

    # Overlong string values from model output clip instead of failing validation
    long_line = ReceiptLine(name="N" * 80, amount=10, item="I" * 80)
    assert len(long_line.name) == 60 and len(long_line.item) == 60
    long_shot = ScreenshotResult(
        doc_type="receipt",
        holdings=[],
        balance=None,
        receipt_amount=10,
        receipt_note="A" * 100,
        receipt_merchant="M" * 80,
        receipt_time="09:45:00 PM EET (UTC+2)",
    )
    assert len(long_shot.receipt_note) == 80 and len(long_shot.receipt_merchant) == 60
    assert readers._normalize_screenshot_result(long_shot).receipt_time == "21:45"

    # English month format
    assert readers._clean_receipt_date("13 Oct 2026") == "2026-10-13"
    assert readers._clean_receipt_date("Oct 13, 2026") == "2026-10-13"

    # OpenAI structured-outputs JSON schema generation accepts ScreenshotResult cleanly
    import openai.lib._parsing._completions as parsing

    schema_param = parsing.type_to_response_format_param(ScreenshotResult)
    assert schema_param["json_schema"]["strict"] is True
