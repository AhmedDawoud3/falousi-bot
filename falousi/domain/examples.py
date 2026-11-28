"""Category path helpers and owner-learned habit/example builders."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from falousi.domain.merchants import normalize

# Categories are paths of any depth, «أكل › قهوة › بن». A flat label is a one-part path.
CATEGORY_SEP = " › "
CATEGORY_DEPTH = 4
CATEGORY_PART = 30
CATEGORY_MAX = CATEGORY_DEPTH * CATEGORY_PART + (CATEGORY_DEPTH - 1) * len(CATEGORY_SEP)
CATEGORY_SPLIT = re.compile(r"[›>/\\]")

LEARN_KINDS = {"free", "fixed", "goal", "income"}
EXAMPLES_MAX = 12
EXAMPLE_PART = 40
HABIT_MIN = 2
NOT_EXAMPLE = re.compile(r"[^\w\s›.\-]")


def category_parts(label: str) -> list[str]:
    """Cleaned parts of a path: at most 4, each at most 30 chars, empty parts dropped."""
    parts = (part.strip()[:CATEGORY_PART].strip() for part in CATEGORY_SPLIT.split(label or ""))
    return [part for part in parts if part][:CATEGORY_DEPTH]


def category_path(label: str) -> str:
    """Format a category label as a normalized breadcrumb path."""
    return CATEGORY_SEP.join(category_parts(label))


def stored_parts(label: str | None) -> list[str]:
    """Parts of a saved path split only on the separator without cutting."""
    return [part.strip() for part in (label or "").split("›") if part.strip()]


def category_key(label: str | None) -> str:
    """Table key of a saved path with each part normalized."""
    return "›".join(normalize(part) for part in stored_parts(label))


def in_category(label: str, key: str) -> bool:
    """True when the label is the node `key` or anywhere under it."""
    own = category_key(label)
    return bool(key) and (own == key or own.startswith(key + "›"))


def category_leaves(paths: list[str]) -> list[str]:
    """Only the deepest paths; their parents are implied."""
    keys = {category_key(path) for path in paths}
    return [
        path
        for path in paths
        if not any(other.startswith(category_key(path) + "›") for other in keys)
    ]


def clean_example(text: Any) -> str:
    """Letters, digits, spaces and the path separator only, cut short."""
    return " ".join(NOT_EXAMPLE.sub(" ", str(text or "")).split())[:EXAMPLE_PART]


def lesson_line(row: dict[str, Any]) -> str:
    """One correction formatted as an example line."""
    parts: list[str] = []
    if row.get("was"):
        parts.append(f"note «{clean_example(row['note'])}»")
    if row.get("category"):
        cat_txt = " › ".join(clean_example(part) for part in stored_parts(row["category"]))
        parts.append(f"category «{cat_txt}»")
    parts.append(f"kind {row['kind']}")
    return f"«{clean_example(row.get('was') or row['note'])}» → " + ", ".join(parts)


def habits(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Owner's usual category per note from recent entries (>= HABIT_MIN occurrences)."""
    seen: dict[str, dict[tuple[str, str], int]] = defaultdict(lambda: defaultdict(int))
    spelled: dict[str, str] = {}
    for row in rows:
        note, category = (row.get("note") or "").strip(), row.get("category") or ""
        if (
            row.get("kind") in LEARN_KINDS
            and note
            and category
            and row.get("source") != "agent"
            and row.get("category_source") != "ai"
        ):
            key = normalize(note)
            seen[key][(category, row["kind"])] += 1
            spelled.setdefault(key, note)
    found: list[dict[str, Any]] = []
    for key, labels in seen.items():
        (category, kind), times = max(labels.items(), key=lambda pair: pair[1])
        if times >= HABIT_MIN:
            found.append(
                {
                    "key": key,
                    "note": spelled[key],
                    "category": category,
                    "kind": kind,
                    "count": times,
                }
            )
    return sorted(found, key=lambda habit: -habit["count"])


def habit_line(habit: dict[str, Any]) -> str:
    """Format one habit dict into a prompt example line."""
    path = " › ".join(clean_example(part) for part in stored_parts(habit["category"]))
    return (
        f"«{clean_example(habit['note'])}» → "
        f"category «{path}», kind {habit['kind']} ({habit['count']} times)"
    )


def relevant_examples(
    text: str,
    lessons: list[dict[str, Any]],
    usual: list[dict[str, Any]],
    limit: int = EXAMPLES_MAX,
    only_matching: bool = False,
) -> list[str]:
    """Rank lessons then habits sharing a word with text first."""
    words = {word for word in normalize(text).split() if len(word) > 1}

    def hits(trigger: str) -> int:
        return len(words & set(normalize(trigger).split()))

    taught = {normalize(row.get("was") or row["note"]) for row in lessons}
    ranked = [
        (hits(row.get("was") or row["note"]), 1, row.get("updated_utc", ""), lesson_line(row))
        for row in lessons
    ]
    ranked += [
        (hits(habit["note"]), 0, f"{habit['count']:06d}", habit_line(habit))
        for habit in usual
        if habit["key"] not in taught
    ]
    if only_matching:
        ranked = [entry for entry in ranked if entry[0] > 0]
    ranked.sort(key=lambda entry: (entry[0] > 0, entry[1], entry[2]), reverse=True)
    return [entry[3] for entry in ranked[:limit]]
