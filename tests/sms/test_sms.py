"""Bank and wallet SMS passed to the bot: through the real webhook, core, reader and storage. Only the model is scripted."""

import json
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from test_session import MODEL, parsed, world  # noqa: F401

from falousi.domain import policy
from falousi.domain.dates import TZ

YESTERDAY = (datetime.now(UTC).astimezone(TZ) - timedelta(days=1)).date()
DEBIT = f"Your CIB card ending 1234 was charged EGP 250.00 at CARREFOUR MAADI on {YESTERDAY:%d/%m}. Available balance EGP 9,876.50"
ARABIC = "تم خصم ١٬٢٥٠ جم من بطاقتك المنتهية ب ٥٦٧٨ لدى صيدلية العزبي. رصيدك المتاح ٣٬٠٠٠ جم"
OTP = "Your OTP for the transaction of EGP 500.00 at AMAZON is 482913. Do not share it with anyone."
PROMO = "عرض خاص! اشتري بكارت البنك الأهلي واحصل على خصم 20% حتى 500 EGP لفترة محدودة"
DECLINED = "Transaction of EGP 1,200.00 at NOON on card ending 1234 was declined due to insufficient funds."
COFFEE_SMS = "InstaPay: You sent EGP 50.00 to Ahmed M. Ref 99812. Your balance is EGP 1,000.00"
TYPED_LONG = "معايا رصيد في حسابك ده؟ لأ أنا قصدي دفعت 50 قهوة النهارده الصبح بعد الشغل"
FORWARDED_SHORT = "سحب 2000 ATM"


def sms(
    kind="money",
    direction="spend",
    amount=None,
    merchant=None,
    account=None,
    to_account=None,
    category=None,
    day=None,
    month=None,
    confidence="high",
):
    return {
        "kind": kind,
        "direction": direction if kind == "money" else None,
        "amount": amount,
        "merchant": merchant,
        "account": account,
        "to_account": to_account,
        "category": category,
        "day": day,
        "month": month,
        "year": None,
        "balance": None,
        "confidence": confidence,
    }


READER = {
    DEBIT: sms(
        amount=250,
        merchant="CARREFOUR MAADI",
        category="سوبرماركت",
        day=YESTERDAY.day,
        month=YESTERDAY.month,
    ),
    ARABIC: sms(amount=1250, merchant="صيدلية العزبي", category="صحة"),
    OTP: sms("not_money"),
    PROMO: sms("not_money"),
    DECLINED: sms("not_money"),
    COFFEE_SMS: sms(amount=50, merchant="Ahmed M."),
    TYPED_LONG: sms("not_bank"),
    FORWARDED_SHORT: sms(direction="own_transfer", amount=2000, account="بنك", to_account="فلوس"),
}
MODEL[TYPED_LONG] = parsed(
    items=[{"amount": 50, "note": "قهوة", "kind": "free", "category": "قهوة", "goal": None}]
)


class SmsWorld:
    """Routes reader calls (by their system prompt) to READER and everything else to the session's script."""

    def __init__(self, session):
        self.world, self.reader_calls, self.broken = session, 0, False
        self.parse = session.foundry
        session.foundry = self.answer

    def answer(self, request):
        sent = json.loads(request.content)["messages"]
        if "passed on" not in sent[0]["content"]:
            return self.parse(request)
        self.reader_calls += 1
        content = json.dumps(READER[sent[-1]["content"]], ensure_ascii=False)
        if self.broken:
            content = json.dumps(READER[sent[-1]["content"]] | {"amount": -5})
        message = {"role": "assistant", "content": content}
        body = {
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": "fake",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        }
        return httpx.Response(200, json=body)


@pytest.fixture
def bank(world, store):  # noqa: F811
    store.merge(
        "accounts",
        "bank",
        {
            "name": "بنك",
            "type": "bank",
            "is_default": False,
            "opening_balance_pt": 0,
            "archived": False,
        },
    )
    return SmsWorld(world)


def live(store):
    return store.rows("transactions", "deleted eq false")


def test_pasted_debit_saves_with_merchant_sms_source_and_stated_date(world, bank, store):  # noqa: F811
    reply = world.deliver({"text": DEBIT})
    assert reply.startswith("من رسالة البنك:\nتمام. 250 ج على «CARREFOUR MAADI».")
    [row] = live(store)
    assert (row["source"], row["note"], row["amount_pt"], row["kind"]) == (
        "sms",
        "CARREFOUR MAADI",
        25_000,
        "free",
    )
    assert row["account"] == "bank"
    assert row["date"] == YESTERDAY.isoformat()


def test_arabic_sms_with_eastern_digits(world, bank, store):  # noqa: F811
    assert "1,250 ج على «صيدلية العزبي»" in world.deliver({"text": ARABIC})
    assert live(store)[0]["amount_pt"] == 125_000


@pytest.mark.parametrize("text", [OTP, PROMO, DECLINED])
def test_non_money_messages_are_ignored(world, bank, store, text):  # noqa: F811
    assert world.deliver({"text": text}) == "تجاهلتها: مش عملية فلوس."
    assert not live(store)


def test_same_amount_logged_by_voice_asks_before_saving(world, bank, store):  # noqa: F811
    world.say("قهوة بخمسين")
    reply = world.deliver({"text": COFFEE_SMS})
    assert "فيه 50 ج على «قهوة» متسجلة" in reply and "أسجل 50 ج على «Ahmed M.» كمان؟" in reply
    assert len(live(store)) == 1
    assert world.type("لأ").startswith("لغيت")
    assert len(live(store)) == 1
    world.deliver({"text": COFFEE_SMS})
    world.type("أيوه")
    store.bust_cache("transactions")
    assert sorted(row["source"] for row in live(store)) == ["sms", "voice"]


def test_same_sms_forwarded_twice_is_saved_once(world, bank, store):  # noqa: F811
    world.deliver({"text": DEBIT})
    assert world.deliver({"text": DEBIT}) == "الرسالة دي متسجلة قبل كده."
    assert len(live(store)) == 1


def test_owner_typed_text_never_reaches_the_reader(world, bank, store):  # noqa: F811
    assert world.type("قهوة بخمسين").startswith("تمام. 50 ج على «قهوة»")
    assert bank.reader_calls == 0
    assert live(store)[0]["source"] == "text"


def test_typed_text_the_reader_calls_not_bank_goes_to_the_parser(world, bank, store):  # noqa: F811
    assert world.type(TYPED_LONG).startswith("تمام. 50 ج على «قهوة»")
    assert bank.reader_calls == 1
    assert live(store)[0]["source"] == "text"


def test_forward_metadata_sends_a_short_message_to_the_reader(world, bank, store):  # noqa: F811
    origin = {"type": "hidden_user", "sender_user_name": "Bank", "date": 1}
    assert "حولت 2,000 ج لـ «فلوس»" in world.deliver(
        {"text": FORWARDED_SHORT, "forward_origin": origin}
    )
    [row] = live(store)
    assert (row["kind"], row["account"], row["to_account"], row["source"]) == (
        "transfer",
        "bank",
        "cash",
        "sms",
    )


def test_no_sms_text_or_amount_in_logs(world, bank, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    world.deliver({"text": DEBIT})
    world.deliver({"text": OTP})
    logged = "\n".join(
        record.getMessage()
        for record in caplog.records
        if record.name.startswith(("falousi", "function"))
    )
    assert logged
    for private in ("CARREFOUR", "250", "1234", "482913", "9,876"):
        assert private not in logged


def test_looks_like_sms():
    for text in (DEBIT, ARABIC, OTP, DECLINED, COFFEE_SMS):
        assert policy.looks_like_sms(text)
    for text in (
        "قهوة 50",
        "قهوة بخمسين",
        "عشا 500 جنيه",
        "coffee 50 EGP",
        "شحنت رصيد موبايل بـ 100 جنيه",
        "/month",
    ):
        assert not policy.looks_like_sms(text)


def test_sms_date():
    today = datetime(2026, 1, 3).date()
    assert policy.sms_date(2, 1, None, today) == "2026-01-02"
    assert (
        policy.sms_date(30, 12, None, today) == "2025-12-30"
    )  # no year: the latest such day not after today
    assert policy.sms_date(30, 12, 25, today) == "2025-12-30"
    assert policy.sms_date(None, None, None, today) == "2026-01-03"
    assert policy.sms_date(31, 2, None, today) == "2026-01-03"  # no such day
    assert policy.sms_date(1, 6, 2025, today) == "2026-01-03"  # too old to trust
    assert policy.sms_date(5, 1, 2026, today) == "2026-01-03"  # in the future


def test_a_failed_reader_falls_back_to_the_parser(world, bank, store):  # noqa: F811
    bank.broken = True
    assert world.type(TYPED_LONG).startswith("تمام. 50 ج على «قهوة»")
    assert live(store)[0]["source"] == "text"
