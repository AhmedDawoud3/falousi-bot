"""Receipt-line category attribution rules and item-memory matching."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from falousi.categories.rules import (
    RuleMatch,
    _first_custom_rule_match,
    _lesson_kind_matches,
    _lesson_text_matches,
    _resolve_target,
)
from falousi.domain import policy


def _line_probe(line: dict[str, Any], row: dict[str, Any]) -> tuple[str, str, str, dict[str, Any]]:
    raw_name = str(line.get("name") or line.get("original") or "").strip()
    raw_orig = str(line.get("original") or "").strip()
    text = f"{raw_name} {raw_orig}".strip() if (raw_orig and raw_orig != raw_name) else raw_name
    ik = policy.table_key(policy.normalize(line.get("item_key") or raw_orig or raw_name))
    probe = {
        "note": text,
        "merchant": "",
        "kind": row.get("kind", "free"),
        "amount_pt": int(line.get("pt") or 0),
    }
    return ik, policy.normalize(raw_name or raw_orig), str(row.get("kind", "free")), probe


def _matching_line_lesson(
    lessons: Sequence[dict[str, Any]],
    ik: str,
    text_norm: str,
    row_kind: str,
) -> dict[str, Any] | None:
    hits = [
        les
        for les in lessons
        if _lesson_kind_matches(les, row_kind)
        and (
            (ik and str(les.get("RowKey") or "") == f"item:{ik}")
            or (text_norm and _lesson_text_matches(les, text_norm))
        )
    ]
    return max(hits, key=lambda item: item.get("updated_utc", "")) if hits else None


def evaluate_line_rules(
    line: dict[str, Any],
    row: dict[str, Any],
    rules: Sequence[dict[str, Any]],
    *,
    lessons: Sequence[dict[str, Any]] = (),
    nodes_by_id: dict[str, dict[str, Any]] | None = None,
) -> RuleMatch | None:
    """Evaluate keyword/regex rules and item/note lessons for a single receipt line."""
    ik, text_norm, row_kind, probe = _line_probe(line, row)
    if not (probe["note"] or ik):
        return None
    line_rules = [r for r in (rules or ()) if r.get("match_type") in ("keyword", "regex")]
    hit = _first_custom_rule_match(probe, line_rules, {}, nodes_by_id)
    if hit:
        return hit
    best = _matching_line_lesson(lessons or (), ik, text_norm, row_kind)
    if not best:
        return None
    tid, tpath = _resolve_target(best["category"], nodes_by_id)
    return RuleMatch(
        rule_id=f"lesson:{best.get('RowKey') or ik}",
        scope="exact",
        target_category_id=tid,
        target_path=tpath,
        reason="Matched owner item memory",
    )
