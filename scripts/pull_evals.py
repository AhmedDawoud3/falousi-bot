"""Download the eval cases saved from traces into private/evals/ (gitignored), with their voice notes.

Usage: python scripts/pull_evals.py https://<app>.azurewebsites.net
Asks for the web password and never stores or prints it. Prints counts only, never a case.
"""

import argparse
import getpass
import json
import sys

import httpx
from common import ROOT, run

OUT = ROOT / "private" / "evals"
EXTENSIONS = {
    "audio/ogg": ".ogg",
    "audio/webm": ".webm",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
}


def pull(http, out=OUT):
    """Write cases.jsonl and audio/<id>.<ext>. Returns (cases, with audio)."""
    cases = http.get("/api/evalcases").raise_for_status().json()["cases"]
    (out / "audio").mkdir(parents=True, exist_ok=True)
    for case in cases:
        if case["audio"]:
            answer = http.get(f"/api/evalcases/{case['id']}/audio").raise_for_status()
            kind = answer.headers.get("content-type", "").split(";")[0]
            (out / "audio" / f"{case['id']}{EXTENSIONS.get(kind, '.ogg')}").write_bytes(
                answer.content
            )
    (out / "cases.jsonl").write_text(
        "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases), encoding="utf-8"
    )
    return len(cases), sum(1 for case in cases if case["audio"])


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument(
        "base", help="the app's address, such as https://<app>.azurewebsites.net"
    )
    base = arguments.parse_args().base.rstrip("/")
    http = httpx.Client(base_url=base, timeout=30)
    answer = http.post(
        "/login", data={"password": getpass.getpass("Web password: ")}, headers={"Origin": base}
    )
    if answer.status_code != 303:
        sys.exit(f"login refused: HTTP {answer.status_code}")
    total, voiced = pull(http)
    print(f"saved {total} cases ({voiced} with audio) to private/evals/")


if __name__ == "__main__":
    run(main)
