from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from falousi.capture.parser import UNKNOWN, ParseResult, parse_text


def result_dict(**overrides):
    base = {
        "intent": "add",
        "items": [{"amount": 50, "note": "قهوة", "kind": "free", "category": "قهوة", "goal": None}],
        "account": None,
        "to_account": None,
        "trade": None,
        "date_offset_days": 0,
        "confidence": "high",
    }
    return base | overrides


def fake_client(outcome):
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        if isinstance(outcome, Exception):
            raise outcome
        message = SimpleNamespace(parsed=outcome)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    completions = SimpleNamespace(parse=parse)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), calls


def validation_error():
    with pytest.raises(ValidationError) as caught:
        ParseResult.model_validate_json("{}")
    return caught.value


def test_valid_add_passes_through():
    parsed = ParseResult.model_validate(result_dict())
    client, _ = fake_client(parsed)
    assert parse_text(client, "parse", "قهوة بخمسين") == parsed


@pytest.mark.parametrize(
    "overrides",
    [
        {"items": [{"amount": -5, "note": "x", "kind": "free", "category": "", "goal": None}]},
        {"items": [{"amount": 0, "note": "x", "kind": "free", "category": "", "goal": None}]},
        {"items": [{"amount": 1.234, "note": "x", "kind": "free", "category": "", "goal": None}]},
        {"items": [{"amount": 5, "note": "x", "kind": "invented", "category": "", "goal": None}]},
        {"date_offset_days": 1},
        {"date_offset_days": -8},
        {"intent": "delete_everything", "items": []},
        {"intent": "undo"},
        {"intent": "remaining"},
        {"intent": "ask"},
        {"intent": "request"},  # a request carries no items: the agent finds the entries itself
        {"intent": "unknown"},
        {"intent": "trade", "items": []},
        {"trade": {"side": "buy", "ticker": "X", "quantity": 1, "price": 1}},
        {
            "intent": "trade",
            "items": [],
            "trade": {"side": "buy", "ticker": "X", "quantity": -1, "price": 1},
        },
    ],
)
def test_invalid_output_is_rejected(overrides):
    with pytest.raises(ValidationError):
        ParseResult.model_validate(result_dict(**overrides))


def test_two_decimals_and_a_valid_trade_are_accepted():
    assert ParseResult.model_validate(
        result_dict(
            items=[{"amount": 5.25, "note": "", "kind": "free", "category": "", "goal": None}]
        )
    )
    assert ParseResult.model_validate(
        result_dict(
            intent="trade",
            items=[],
            trade={"side": "sell", "ticker": "X", "quantity": 2, "price": 3.5},
        )
    )


def test_note_is_capped():
    item = {"amount": 5, "note": "ن" * 200, "kind": "free", "category": "", "goal": None}
    assert len(ParseResult.model_validate(result_dict(items=[item])).items[0].note) == 80


def test_model_output_failing_validation_becomes_unknown():
    client, _ = fake_client(validation_error())
    assert parse_text(client, "parse", "أي حاجة") == UNKNOWN


def test_empty_model_output_becomes_unknown():
    client, _ = fake_client(None)
    assert parse_text(client, "parse", "أي حاجة") == UNKNOWN


def test_transport_errors_are_not_hidden_as_unknown():
    client, _ = fake_client(TimeoutError())
    with pytest.raises(TimeoutError):
        parse_text(client, "parse", "أي حاجة")


def test_prompt_receives_data_and_transcript_stays_in_user_message():
    client, calls = fake_client(UNKNOWN)
    parse_text(client, "parse", "نص المستخدم", categories=["قهوة"], goals=[], accounts=["كاش"])
    system, user = calls[0]["messages"]
    assert "Category tree (each path implies its parents): قهوة" in system["content"]
    assert "Active goals: (none)" in system["content"]
    assert "Accounts: كاش" in system["content"]
    assert "{categories}" not in system["content"]
    assert "نص المستخدم" not in system["content"]
    assert user == {"role": "user", "content": "نص المستخدم"}
