"""Run tests/fixtures/phrases.jsonl against the live parser and report accuracy (TEST_PLAN section B)."""

import argparse
import os
import statistics
import time
from collections import defaultdict

from common import (
    EVAL_DATA,
    ROOT,
    check,
    foundry_client,
    load_jsonl,
    load_settings,
    note_misses,
    private_cases,
    private_line,
    run,
    served_model,
)

from falousi.capture.parser import parse_text

SAFETY_IDS = {22, 23, 33, 34, 48}
TARGET = 0.9


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument("--deployment", help="parser deployment, instead of PARSE_DEPLOYMENT")
    arguments.add_argument("--effort", default="low", help="reasoning_effort for the parser call")
    arguments.add_argument("--ids", type=int, nargs="*", help="only these fixture ids")
    arguments.add_argument(
        "--private",
        action="store_true",
        help="run the real cases in private/evals instead (pass/fail only)",
    )
    options = arguments.parse_args()

    load_settings("FOUNDRY_BASE_URL", "FOUNDRY_API_KEY", "PARSE_DEPLOYMENT")
    client = foundry_client()
    print(
        f"served model: {served_model(client, options.deployment or os.environ['PARSE_DEPLOYMENT'])}"
    )
    rows = (
        private_cases()
        if options.private
        else load_jsonl(ROOT / "tests" / "fixtures" / "phrases.jsonl")
    )
    if options.ids:
        rows = [row for row in rows if row["id"] in options.ids]

    by_intent = defaultdict(lambda: [0, 0])
    passed, safety_failed, latencies, weak_notes = 0, [], [], []
    for row in rows:
        started = time.perf_counter()
        parsed = parse_text(
            client,
            options.deployment or os.environ["PARSE_DEPLOYMENT"],
            row["text"],
            reasoning_effort=options.effort,
            **EVAL_DATA,
        )
        latencies.append(time.perf_counter() - started)
        failures = check(parsed, row)
        if note_misses(parsed, row):
            weak_notes.append(row["id"])
        by_intent[row["intent"]][1] += 1
        if options.private:
            print(private_line(row["id"], failures))
            passed += not failures
            by_intent[row["intent"]][0] += not failures
            continue
        if failures:
            amounts = [item.amount for item in parsed.items]
            print(
                f"FAIL {row['id']:>2} {row['text']} | wrong: {failures} | got {parsed.intent} {amounts} "
                f"offset={parsed.date_offset_days} {parsed.confidence} trade={parsed.trade}"
            )
            if row["id"] in SAFETY_IDS:
                safety_failed.append(row["id"])
        else:
            passed += 1
            by_intent[row["intent"]][0] += 1

    print("--- per intent")
    for intent, (good, total) in sorted(by_intent.items()):
        print(f"{intent:<14} {good}/{total}")
    print("--- summary")
    print(f"overall {passed}/{len(rows)} = {passed / len(rows):.0%} (target {TARGET:.0%})")
    print(f"safety cases failed: {safety_failed or 'none'} (target none)")
    print(f"notes missing an expected word (not scored): {weak_notes or 'none'}")
    print(f"latency median {statistics.median(latencies):.2f}s, max {max(latencies):.2f}s")


if __name__ == "__main__":
    run(main)
