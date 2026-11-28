"""Account balances, shared money splits, and person ledger math."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any


def account_balances(
    accounts: list[dict[str, Any]], transactions: list[dict[str, Any]]
) -> dict[str, int]:
    """Opening balance + income/refunds - spending +- transfers, for non-deleted rows."""
    balances = {account["RowKey"]: account.get("opening_balance_pt", 0) for account in accounts}
    for row in transactions:
        if row["kind"] in ("income", "from_person", "refund"):
            balances[row["account"]] += row["amount_pt"]
        else:
            balances[row["account"]] -= row["amount_pt"]
            if row["kind"] == "transfer":
                balances[row["to_account"]] += row["amount_pt"]
    return balances


def my_share(row: dict[str, Any]) -> int:
    """What a row really cost the owner. Older rows have no split, so all of it was theirs."""
    return row.get("my_share_pt", row["amount_pt"])


def free_delta(row: dict[str, Any]) -> int:
    """Signed contribution to free-spending totals: refunds reduce free spend."""
    share = my_share(row)
    return -share if row.get("kind") == "refund" else share


def display_amount(row: dict[str, Any]) -> int:
    """The amount to show: what left the pocket or, when someone else paid, the owner's part."""
    return row["amount_pt"] or my_share(row)


def shares_of(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Decode JSON share entries on a transaction row."""
    return json.loads(row.get("shares") or "[]")


def person_balances(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Per person: positive means they owe the owner, negative means the owner owes them."""
    balances: dict[str, int] = defaultdict(int)
    for row in rows:
        for share in shares_of(row):
            balances[share["person"]] += share["pt"]
    return balances


def person_formula_breakdown(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Exact per-person and overall share totals for People formula popovers."""
    positive: dict[str, int] = defaultdict(int)
    negative: dict[str, int] = defaultdict(int)
    balances: dict[str, int] = defaultdict(int)
    for row in rows:
        for share in shares_of(row):
            person = share["person"]
            pt = share["pt"]
            balances[person] += pt
            if pt > 0:
                positive[person] += pt
            elif pt < 0:
                negative[person] += -pt
    owed_to_me = sum(bal for bal in balances.values() if bal > 0)
    i_owe = sum(-bal for bal in balances.values() if bal < 0)
    return {
        "people": {
            person: {
                "positive_pt": positive[person],
                "negative_pt": negative[person],
                "balance_pt": balances[person],
            }
            for person in set(balances) | set(positive) | set(negative)
        },
        "summary": {
            "owed_to_me_pt": owed_to_me,
            "i_owe_pt": i_owe,
            "net_pt": owed_to_me - i_owe,
        },
    }


def corrected_fields(row: dict[str, Any], amount_pt: int) -> dict[str, Any] | None:
    """Fields a corrected amount changes, or None if others' shares exceed amount_pt."""
    shares = shares_of(row)
    if row["kind"] in ("to_person", "from_person"):
        sign = 1 if row["kind"] == "to_person" else -1
        moved = [{"person": share["person"], "pt": sign * amount_pt} for share in shares]
        return {"amount_pt": amount_pt, "shares": json.dumps(moved, ensure_ascii=False)}
    if not row["amount_pt"] and shares:
        moved = [{"person": share["person"], "pt": -amount_pt} for share in shares]
        return {"my_share_pt": amount_pt, "shares": json.dumps(moved, ensure_ascii=False)}
    others = sum(share["pt"] for share in shares if share["pt"] > 0)
    if others > amount_pt:
        return None
    return {"amount_pt": amount_pt, "my_share_pt": amount_pt - others}
