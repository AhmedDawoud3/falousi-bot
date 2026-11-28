"""Gate G1b: copy text samples from tests/samples/raw to tests/samples/masked with digits and tickers hidden.

Digits become 9, runs of capitals become XXXX. Images are not masked here: blur them yourself or describe the layout.
Prints file names only, never contents.
"""

import re
import shutil

from common import ROOT, run

RAW = ROOT / "tests" / "samples" / "raw"
MASKED = ROOT / "tests" / "samples" / "masked"
TEXT_TYPES = {".txt", ".eml", ".html", ".json", ".jsonl", ".csv", ".md"}
EASTERN_DIGITS = re.compile(r"[٠-٩]")


def mask(text):
    text = re.sub(r"\d", "9", EASTERN_DIGITS.sub("9", text))
    return re.sub(r"\b[A-Z]{2,6}\b", "XXXX", text)


def main():
    MASKED.mkdir(parents=True, exist_ok=True)
    for path in sorted(RAW.iterdir()):
        target = MASKED / path.name
        if path.suffix.lower() in TEXT_TYPES:
            target.write_text(
                mask(path.read_text(encoding="utf-8", errors="replace")), encoding="utf-8"
            )
            print(f"masked {path.name}")
        else:
            print(f"skipped {path.name}: blur images yourself, then put them in {MASKED.name}/")


if __name__ == "__main__":
    shutil.os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    run(main)
