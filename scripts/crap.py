"""CRAP scores and near-duplicate functions, for the ub-mode review.

CRAP = complexity^2 * (1 - coverage)^3 + complexity. ub-mode wants every function under 10.
Duplicates: function bodies whose normalized token streams are >= 0.8 similar.

Run the tests with coverage first:
  .venv/Scripts/python.exe -m pytest --cov=falousi --cov=function_app --cov-report=json:.coverage-out/cov.json
then:
  .venv/Scripts/python.exe scripts/crap.py [--min 10] [--dup 0.8]
"""

import argparse
import ast
import difflib
import io
import json
import tokenize
from pathlib import Path

from radon.complexity import cc_visit

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "function_app.py", *sorted((ROOT / "falousi").rglob("*.py"))]
MIN_DUP_TOKENS = 40
KEYWORDS = {
    "if",
    "else",
    "elif",
    "for",
    "while",
    "return",
    "try",
    "except",
    "with",
    "def",
    "in",
    "not",
    "and",
    "or",
}


def crap(complexity, coverage):
    return complexity**2 * (1 - coverage) ** 3 + complexity


def _functions(blocks):
    for block in blocks:
        if hasattr(block, "methods"):
            yield from block.methods
        else:
            yield block
        yield from _functions(getattr(block, "closures", []))


def scores(cov):
    rows = []
    for path in SOURCES:
        rel = path.relative_to(ROOT).as_posix()
        data = cov["files"].get(rel) or cov["files"].get(rel.replace("/", "\\"))
        executed = set(data["executed_lines"]) if data else set()
        missing = set(data["missing_lines"]) if data else set()
        for fn in _functions(cc_visit(path.read_text(encoding="utf-8"))):
            lines = set(range(fn.lineno, fn.endline + 1))
            run, miss = len(lines & executed), len(lines & missing)
            coverage = run / (run + miss) if run + miss else 0.0
            rows.append(
                (
                    crap(fn.complexity, coverage),
                    fn.complexity,
                    coverage,
                    f"{rel}:{fn.lineno}",
                    fn.fullname,
                )
            )
    return sorted(set(rows), reverse=True)


def _tokens(source):
    kinds = {tokenize.NAME: "N", tokenize.NUMBER: "0", tokenize.STRING: "S"}
    keep = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type in (
            tokenize.COMMENT,
            tokenize.NL,
            tokenize.NEWLINE,
            tokenize.INDENT,
            tokenize.DEDENT,
        ):
            continue
        keep.append(
            tok.string
            if tok.type == tokenize.OP or tok.string in KEYWORDS
            else kinds.get(tok.type, "")
        )
    return keep


def duplicates(threshold):
    bodies = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                toks = _tokens(ast.get_source_segment(text, node) or "")
                if len(toks) >= MIN_DUP_TOKENS:
                    bodies.append((f"{rel}:{node.lineno} {node.name}", toks))
    pairs = []
    for i, (name_a, a) in enumerate(bodies):
        for name_b, b in bodies[i + 1 :]:
            if min(len(a), len(b)) / max(len(a), len(b)) < threshold:
                continue
            ratio = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
            if ratio >= threshold:
                pairs.append((ratio, name_a, name_b))
    return sorted(pairs, reverse=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min", type=float, default=10)
    parser.add_argument("--dup", type=float, default=0.8)
    parser.add_argument("--cov", default=str(ROOT / ".coverage-out" / "cov.json"))
    args = parser.parse_args()
    cov = json.loads(Path(args.cov).read_text(encoding="utf-8"))
    print(f"CRAP >= {args.min}")
    for score, cc, coverage, where, name in scores(cov):
        if score >= args.min:
            print(f"{score:7.1f}  cc={cc:<3} cov={coverage:4.0%}  {where}  {name}")
    print(f"\nDuplicates >= {args.dup}")
    for ratio, a, b in duplicates(args.dup):
        print(f"{ratio:.2f}  {a}  <->  {b}")


if __name__ == "__main__":
    main()
