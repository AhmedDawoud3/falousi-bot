"""Gate G1b: run the readers on raw samples and print pass or fail per field, never the values (TEST_PLAN section C).

tests/samples/raw/labels.jsonl has one object per sample:
  {"file": "a.txt", "subject": "", "balance": 51000.5, "trades": [{"side": "buy", "ticker": "X", "quantity": 1, "price": 2, "fees": 0}]}
  {"file": "b.png", "holdings": [{"ticker": "X", "value": 100, "profit_loss": -5, "quantity": 2}], "balance": null}
Target: every amount exact in at least 90% of samples, and low confidence or unknown rather than a silent wrong value on the rest.
"""

import mimetypes
import os

from common import ROOT, foundry_client, load_jsonl, load_settings, run

from falousi import readers

RAW = ROOT / "tests" / "samples" / "raw"
TARGET = 0.9
TOLERANCE = 0.001


def same(got, want):
    return (got is None) == (want is None) and (got is None or abs(got - want) <= TOLERANCE)


def trades_match(got, want):
    if len(got) != len(want):
        return False
    pairs = zip(sorted(got, key=lambda t: t.price), sorted(want, key=lambda t: t["price"]))
    return all(
        a.side == b["side"] and same(a.quantity, b["quantity"]) and same(a.price, b["price"])
        for a, b in pairs
    )


HOLDING_FIELDS = (
    "value",
    "profit_loss",
    "profit_loss_percent",
    "quantity",
    "average_cost",
    "purchase_value",
    "last_price",
)


def holding_fields(got, want):
    """Pass or fail per field across a sample's holdings. Fields a label leaves out must be null or unchecked."""
    fields = {"holdings_found": len(got) == len(want)}
    for label in want:
        found = next((row for row in got if label["ticker"].lower() in row.ticker.lower()), None)
        for name in HOLDING_FIELDS:
            if name in label:
                passed = found is not None and same(getattr(found, name), label[name])
                fields[name] = fields.get(name, True) and passed
    return fields


def main():
    load_settings("FOUNDRY_BASE_URL", "FOUNDRY_API_KEY")
    client = foundry_client()
    text_model = os.environ.get("ANALYSIS_DEPLOYMENT") or os.environ["PARSE_DEPLOYMENT"]
    image_model = os.environ.get("VISION_DEPLOYMENT") or text_model
    labels = load_jsonl(RAW / "labels.jsonl")
    exact, silent_wrong = 0, 0
    for label in labels:
        path = RAW / label["file"]
        media = mimetypes.guess_type(path.name)[0] or ""
        if media.startswith("image/"):
            result = readers.read_screenshot(client, image_model, path.read_bytes(), media)
            fields = holding_fields(result.holdings, label.get("holdings", [])) | {
                "balance": same(result.balance, label.get("balance"))
            }
            fields["adds_up"] = all(readers.holding_adds_up(row) for row in result.holdings)
        else:
            body = path.read_text(encoding="utf-8", errors="replace")
            result = readers.read_email(client, text_model, label.get("subject", ""), body)
            fields = {
                "trades": trades_match(result.trades, label.get("trades", [])),
                "balance": same(result.balance, label.get("balance")),
            }
        right = all(fields.values())
        exact += right
        silent_wrong += not right and result.confidence != "low"
        shown = " ".join(
            f"{name}={'pass' if passed else 'FAIL'}" for name, passed in fields.items()
        )
        print(f"{label['file']}: {shown} confidence={result.confidence}")
    print(
        f"exact {exact}/{len(labels)} (target {TARGET:.0%}), silent wrong values: {silent_wrong} (target 0)"
    )


if __name__ == "__main__":
    run(main)
