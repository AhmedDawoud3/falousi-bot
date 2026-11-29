import httpx
from common import check, describe_error, scrub

from falousi.capture.parser import ParseResult


def parsed(**overrides):
    item = {"amount": 50, "note": "قهوة", "kind": "free", "category": "قهوة", "goal": None}
    base = {
        "intent": "add",
        "items": [item],
        "account": None,
        "to_account": None,
        "trade": None,
        "date_offset_days": 0,
        "confidence": "high",
    }
    return ParseResult.model_validate(base | overrides)


def item(amount, kind="free"):
    return {"amount": amount, "note": "", "kind": kind, "category": "", "goal": None}


def test_match_passes_and_note_is_ignored():
    assert check(parsed(), {"intent": "add", "amounts": [50], "note_hint": ["شاي"]}) == []


def test_amount_order_does_not_matter():
    assert check(parsed(items=[item(15), item(50)]), {"intent": "add", "amounts": [50, 15]}) == []


def test_each_wrong_field_is_named():
    assert check(parsed(), {"intent": "income", "amounts": [50]}) == ["intent"]
    assert check(parsed(), {"intent": "add", "amounts": [60]}) == ["amounts"]
    assert check(parsed(), {"intent": "add", "amounts": []}) == ["amounts"]
    assert check(parsed(), {"intent": "add", "amounts": [50], "date_offset_days": -1}) == ["date"]
    assert check(parsed(), {"intent": "add", "amounts": [50], "low_confidence": True}) == [
        "confidence"
    ]
    assert check(parsed(), {"intent": "add", "amounts": [50], "kind": "fixed"}) == ["kind"]


def test_trade_fields_are_checked():
    trade = {"side": "buy", "ticker": "X", "quantity": 10, "price": 200}
    result = parsed(intent="trade", items=[], trade=trade)
    want = {"intent": "trade", "amounts": [], "side": "buy", "quantity": 10, "price": 200}
    assert check(result, want) == []
    assert check(result, want | {"price": 300}) == ["price"]
    assert check(parsed(), {"intent": "add", "amounts": [50], "side": "buy"}) == ["side"]


def test_secrets_never_survive_error_text(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:SECRET")
    monkeypatch.setenv("INBOUND_SMS_SECRET", "sms-secret-value")
    url = "https://api.telegram.org/bot123:SECRET/getMe"
    assert "SECRET" not in scrub(f"failed {url}")
    assert "sms-secret-value" not in scrub("header sms-secret-value")
    request = httpx.Request("POST", url)
    error = httpx.HTTPStatusError(
        f"Client error for url {url}",
        request=request,
        response=httpx.Response(401, request=request),
    )
    text = describe_error(error)
    assert "SECRET" not in text
    assert "HTTPStatusError" in text
    assert "401" in text
