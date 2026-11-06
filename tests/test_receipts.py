"""Receipts: a clear one saves as the owner's own spending with its lines kept for a split; an unclear one asks; one a
bank SMS already logged goes onto that entry; a photo's caption goes to the chat; the chat knows the latest receipt."""

import json
from datetime import date, timedelta

from helpers import NOW, Bot
from test_agent import Model
from test_thndr import shot

from falousi import policy, telegram
from falousi.agent import Agent
from falousi.readers import ReceiptLine, SmsResult

LINES = [ReceiptLine(name="برجر", amount=300), ReceiptLine(name="بيتزا", amount=500), ReceiptLine(name="خصم", amount=-100)]


def receipt(**fields):
    base = {"doc_type": "receipt", "receipt_amount": 875.6, "receipt_note": "مطعم الحسين", "receipt_date": None,
            "receipt_lines": LINES, "receipt_vat": 98.0, "receipt_service": 77.6, "receipt_category": "أكل › مطاعم"}
    return shot(**(base | fields))


def test_a_clear_receipt_saves_as_mine_with_its_lines(store):
    bot = Bot(store)
    reply = bot.core.handle_screenshot(receipt(), "telegram", "p1", NOW)
    assert reply.startswith("تمام. 875.6 ج على «مطعم الحسين»") and "قولي مين" in reply
    [row] = bot.saved()
    assert (row["amount_pt"], row["my_share_pt"], row["category"], row["source"]) == (87560, 87560, "أكل › مطاعم", "screenshot")
    kept = json.loads(row["receipt"])
    assert kept == {"merchant": "مطعم الحسين", "lines": [{"name": "برجر", "pt": 30000}, {"name": "بيتزا", "pt": 50000}, {"name": "خصم", "pt": -10000}],
                    "vat_pt": 9800, "service_pt": 7760, "total_pt": 87560}
    assert store.get("state", "last-receipt")["row"] == row["RowKey"]


def test_lines_that_do_not_make_the_total_ask_first(store):
    bot = Bot(store)
    reply = bot.core.handle_screenshot(receipt(receipt_amount=1200), "telegram", "p1", NOW)
    assert "صح؟" in reply and not bot.saved()
    bot.say("أيوه")
    [row] = bot.saved()
    assert json.loads(row["receipt"])["total_pt"] == 120000  # kept for a split, even though the lines are unsure


def test_an_unclear_receipt_asks_first(store):
    bot = Bot(store)
    assert "صح؟" in bot.core.handle_screenshot(receipt(confidence="medium"), "telegram", "p1", NOW)
    assert not bot.saved()


def test_a_receipt_for_a_payment_a_bank_sms_logged_goes_onto_that_entry(store):
    bot = Bot(store)
    sms = SmsResult(kind="money", direction="spend", amount=875.6, merchant="CIB POS 4411", account=None, to_account=None,
                    category=None, day=None, month=None, year=None, balance=None, confidence="high")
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

    message = {"message_id": 5, "photo": [{"file_id": "a", "file_size": 10}], "caption": "عمر عليه البرجر وحولهم إنستاباي"}
    reply = telegram._route(message, bot.core, FakeTelegram(), None, NOW, on_ask, lambda image, kind: receipt())
    assert asked == [("عمر عليه البرجر وحولهم إنستاباي", 1)]  # the receipt was saved before the chat reads the caption
    assert reply.text.endswith("بشوف وأرد عليك.")
    holdings = {"message_id": 6, "photo": [{"file_id": "b", "file_size": 10}], "caption": "ثاندر"}
    telegram._route(holdings, bot.core, FakeTelegram(), None, NOW, on_ask, lambda image, kind: shot())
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
