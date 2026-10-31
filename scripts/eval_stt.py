"""Gate G1: run the recorded notes through each transcription setup plus the parser (TEST_PLAN section A)."""

import argparse
import os
import statistics
import time

import httpx
from common import EVAL_DATA, ROOT, check, foundry_client, load_jsonl, load_settings, run

from falousi.parser import parse_text
from falousi.transcribe import audio_client, transcribe

GATE_PASS = 18
AZURE_SPEECH = "ar-EG"
SPEECH_URL = "https://swedencentral.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1"


def azure_speech(audio):
    response = httpx.post(
        SPEECH_URL,
        params={"language": AZURE_SPEECH},
        headers={"Ocp-Apim-Subscription-Key": os.environ["FOUNDRY_API_KEY"], "Content-Type": "audio/ogg; codecs=opus"},
        content=audio,
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("DisplayText", "")


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument("--deployments", nargs="+", default=["transcribe", "transcribe-mini"])
    options = arguments.parse_args()

    load_settings("FOUNDRY_BASE_URL", "FOUNDRY_API_KEY", "PARSE_DEPLOYMENT")
    client = foundry_client()
    speech = audio_client(os.environ["FOUNDRY_BASE_URL"], os.environ["FOUNDRY_API_KEY"])
    labels = load_jsonl(ROOT / "tests" / "fixtures" / "voice_labels.jsonl")
    summary = []
    parsed_cache = {}

    for deployment in options.deployments:
        for hint in (False,) if deployment == AZURE_SPEECH else (True, False):
            print(f"\n=== {deployment}, hint {'on' if hint else 'off'}")
            passed, latencies = 0, []
            for label in labels:
                path = ROOT / "tests" / "audio" / f"{label['id']:02}.ogg"
                if not path.exists():
                    print(f"{label['id']:>2} missing")
                    continue
                started = time.perf_counter()
                audio = path.read_bytes()
                if deployment == AZURE_SPEECH:
                    heard = azure_speech(audio)
                else:
                    heard = transcribe(speech, deployment, audio, path.name, hint=hint)
                latencies.append(time.perf_counter() - started)
                if heard not in parsed_cache:
                    parsed_cache[heard] = parse_text(client, os.environ["PARSE_DEPLOYMENT"], heard, **EVAL_DATA)
                failures = check(parsed_cache[heard], label)
                passed += not failures
                print(f"{label['id']:>2} {'pass' if not failures else 'FAIL ' + str(failures)} | said: {label['say']} | heard: {heard}")
            summary.append((deployment, hint, passed, statistics.median(latencies) if latencies else 0))

    print("\n=== Gate G1 summary")
    for deployment, hint, passed, median in summary:
        verdict = "meets gate" if passed >= GATE_PASS else "below gate"
        print(f"{deployment:<18} hint {'on ' if hint else 'off'} {passed}/{len(labels)} {verdict}, median stt {median:.2f}s")


if __name__ == "__main__":
    run(main)
