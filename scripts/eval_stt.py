"""Gate G1: run the recorded notes through transcription plus the parser (TEST_PLAN section A)."""

import argparse
import os
import statistics
import time

import httpx
from common import (
    EVAL_DATA,
    PRIVATE_EVALS,
    ROOT,
    check,
    foundry_client,
    load_jsonl,
    load_settings,
    private_cases,
    private_line,
    run,
    served_model,
)

from falousi.capture.parser import parse_text
from falousi.capture.transcribe import transcribe

GATE_PASS = 18


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument("--parse", help="parser deployment, instead of PARSE_DEPLOYMENT")
    arguments.add_argument("--effort", default="low", help="reasoning_effort for the parser call")
    arguments.add_argument(
        "--private",
        action="store_true",
        help="run the real voice cases in private/evals (pass/fail only)",
    )
    options = arguments.parse_args()

    load_settings("FOUNDRY_BASE_URL", "FOUNDRY_API_KEY", "PARSE_DEPLOYMENT")
    client = foundry_client()
    print(f"served model: {served_model(client, options.parse or os.environ['PARSE_DEPLOYMENT'])}")
    http = httpx.Client()
    if options.private:
        run_private(client, http, options)
        return
    labels = load_jsonl(ROOT / "tests" / "fixtures" / "voice_labels.jsonl")
    passed, stt_seconds, total_seconds = 0, [], []
    for label in labels:
        path = ROOT / "tests" / "audio" / f"{label['id']:02}.ogg"
        if not path.exists():
            print(f"{label['id']:>2} missing")
            continue
        started = time.perf_counter()
        heard = transcribe(
            http, os.environ["FOUNDRY_BASE_URL"], os.environ["FOUNDRY_API_KEY"], path.read_bytes()
        )
        transcribed = time.perf_counter()
        deployment = options.parse or os.environ["PARSE_DEPLOYMENT"]
        parsed = parse_text(client, deployment, heard, reasoning_effort=options.effort, **EVAL_DATA)
        stt_seconds.append(transcribed - started)
        total_seconds.append(time.perf_counter() - started)
        failures = check(parsed, label)
        passed += not failures
        notes = [item.note for item in parsed.items]
        verdict = "pass" if not failures else f"FAIL {failures}"
        print(
            f"{label['id']:>2} {verdict} | said: {label['say']} | heard: {heard} | notes: {notes}"
        )

    verdict = "meets gate" if passed >= GATE_PASS else "below gate"
    print(
        f"\n{passed}/{len(labels)} {verdict}. Median transcription {statistics.median(stt_seconds):.2f}s, "
        f"median with parsing {statistics.median(total_seconds):.2f}s, slowest {max(total_seconds):.2f}s"
    )


def run_private(client, http, options):
    """Real voice notes saved from traces. Prints ids and failing field names only."""
    types = {".ogg": "audio/ogg", ".webm": "audio/webm", ".wav": "audio/wav", ".mp3": "audio/mpeg"}
    passed = total = 0
    for case in private_cases():
        found = sorted((PRIVATE_EVALS / "audio").glob(f"{case['id']}.*"))
        if not case.get("audio") or not found:
            continue
        heard = transcribe(
            http,
            os.environ["FOUNDRY_BASE_URL"],
            os.environ["FOUNDRY_API_KEY"],
            found[0].read_bytes(),
            types.get(found[0].suffix, "audio/ogg"),
        )
        parsed = parse_text(
            client,
            options.parse or os.environ["PARSE_DEPLOYMENT"],
            heard,
            reasoning_effort=options.effort,
            **EVAL_DATA,
        )
        failures = check(parsed, case)
        print(private_line(case["id"], failures))
        passed += not failures
        total += 1
    print(f"\n{passed}/{total} real voice cases pass")


if __name__ == "__main__":
    run(main)
