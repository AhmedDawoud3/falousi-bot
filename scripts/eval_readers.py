"""Gate G1b: run the readers on raw samples and print pass or fail per field, never the values (TEST_PLAN section C).

tests/samples/raw/labels.jsonl has one object per sample:
  {"file": "a.txt", "subject": "", "balance": 51000.5, "trades": [{"side": "buy", "ticker": "X", "quantity": 1, "price": 2, "fees": 0}]}
  {"file": "b.png", "holdings": [{"ticker": "X", "value": 100}], "balance": null}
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
    return all(a.side == b["side"] and same(a.quantity, b["quantity"]) and same(a.price, b["price"]) for a, b in pairs)


def holdings_match(got, want):
    if len(got) != len(want):
        return False
    pairs = zip(sorted(got, key=lambda h: h.value), sorted(want, key=lambda h: h["value"]))
    return all(same(a.value, b["value"]) for a, b in pairs)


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
            fields = {"holdings": holdings_match(result.holdings, label.get("holdings", [])), "balance": same(result.balance, label.get("balance"))}
        else:
            body = path.read_text(encoding="utf-8", errors="replace")
            result = readers.read_email(client, text_model, label.get("subject", ""), body)
            fields = {"trades": trades_match(result.trades, label.get("trades", [])), "balance": same(result.balance, label.get("balance"))}
        right = all(fields.values())
        exact += right
        silent_wrong += not right and result.confidence != "low"
        shown = " ".join(f"{name}={'pass' if passed else 'FAIL'}" for name, passed in fields.items())
        print(f"{label['file']}: {shown} confidence={result.confidence}")
    print(f"exact {exact}/{len(labels)} (target {TARGET:.0%}), silent wrong values: {silent_wrong} (target 0)")


if __name__ == "__main__":
    run(main)
