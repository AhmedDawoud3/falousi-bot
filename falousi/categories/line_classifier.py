"""Per-line deterministic rule matching, item memory, and v2 AI line classification."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from falousi import trace, usage
from falousi.categories import line_rules, rules, taxonomy
from falousi.categories.line_llm import (
    PROMPTS_DIR,
    llm_decide_lines,
    run_legacy_lines_ai,
    run_v2_lines_ai,
)
from falousi.domain import policy

__all__ = [
    "PROMPTS_DIR",
    "classify_receipt_lines",
    "learn_receipt_lines",
    "llm_decide_lines",
]


def _learnable_item(line: dict[str, Any]) -> tuple[str, str] | None:
    if line.get("category_source") != "owner" or not line.get("category"):
        return None
    raw_name = str(line.get("original") or line.get("name") or "").strip()
    if not raw_name:
        return None
    cat_leaf = (policy.stored_parts(line["category"]) or [""])[-1]
    if not line.get("item_key") and policy.normalize(raw_name) == policy.normalize(cat_leaf):
        return None
    ik = policy.table_key(policy.normalize(raw_name))[:80]
    return (f"item:{ik}"[:100], raw_name[:80]) if ik else None


def learn_receipt_lines(
    store: Any,
    v2_receipt: dict[str, Any] | None,
    kind: str,
    now: datetime,
    *,
    max_lessons: int = 200,
) -> int:
    """Record owner-categorized receipt line items into `lessons` for $0 cross-store reuse."""
    if not isinstance(v2_receipt, dict) or kind not in policy.LEARN_KINDS:
        return 0
    learned = 0
    for line in v2_receipt.get("lines") or ():
        target = _learnable_item(line)
        if not target:
            continue
        key, raw_name = target
        known = store.get("lessons", key) or {}
        store.merge(
            "lessons",
            key,
            {
                "note": raw_name,
                "was": "",
                "category": line["category"],
                "kind": kind,
                "count": int(known.get("count") or 0) + 1,
                "updated_utc": now.isoformat(),
            },
        )
        learned += 1
    if learned:
        all_lessons = sorted(
            store.rows("lessons"), key=lambda row: row.get("updated_utc", ""), reverse=True
        )
        for stale in all_lessons[max_lessons:]:
            store.delete("lessons", stale["RowKey"])
    return learned


def _target_lines(
    lines: list[dict[str, Any]], *, force_ai: bool, include_owner: bool
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ln in lines:
        if not str(ln.get("name") or ln.get("original") or "").strip():
            continue
        is_owner = ln.get("category_source") == "owner"
        if include_owner or (not is_owner and (force_ai or not ln.get("category"))):
            out.append(ln)
    return out


def _apply_line_rules(
    targets: list[dict[str, Any]],
    row: dict[str, Any],
    catrules_rows: Any,
    lessons: Any,
    nodes: dict[str, dict[str, Any]],
    *,
    force_ai: bool,
) -> tuple[int, list[dict[str, Any]], dict[str, str]]:
    changed = 0
    pending: list[dict[str, Any]] = []
    allowed_roots: dict[str, str] = {}
    for ln in targets:
        hit = (
            None
            if force_ai
            else line_rules.evaluate_line_rules(
                ln, row, catrules_rows, lessons=lessons, nodes_by_id=nodes
            )
        )
        matched_rule = bool(hit and hit.scope in ("exact", "subtree"))
        trace.decision(
            "receipt_line_rule",
            {"line_id": ln.get("id", ""), "name": ln.get("name") or ln.get("original") or ""},
            {"scope": hit.scope, "rule_id": hit.rule_id, "target": hit.target_path}
            if hit
            else None,
            matched=matched_rule,
            force_ai=force_ai,
        )
        if hit and hit.scope == "exact" and hit.target_path:
            ln["category"] = hit.target_path
            ln["category_id"] = hit.target_category_id
            ln["category_source"] = "rule"
            changed += 1
            continue
        if hit and hit.scope == "subtree" and hit.target_category_id:
            allowed_roots[ln["id"]] = hit.target_category_id
        pending.append(ln)
    return changed, pending, allowed_roots


def _ai_classify_pending(
    core: Any,
    row: dict[str, Any],
    v2: dict[str, Any],
    pending: list[dict[str, Any]],
    allowed_roots: dict[str, str],
    nodes: dict[str, dict[str, Any]],
    *,
    dry_run: bool,
    force_ai: bool,
    audit: Any,
    run_id: str,
    now: datetime,
) -> int:
    if not pending or usage.over_cap(core.store, now):
        return 0
    fn_v2 = getattr(core, "_categorize_lines_v2", None)
    fn_legacy = getattr(core, "_categorize_lines", None)
    if fn_v2 is None and fn_legacy is None:
        return 0
    merchant = v2.get("merchant") or row.get("merchant") or ""
    query = f"{row.get('note', '')} {merchant}".strip()
    examples = [] if force_ai else core.examples(query, only_matching=True)
    if fn_v2 is not None:
        return run_v2_lines_ai(
            core,
            fn_v2,
            v2,
            merchant,
            pending,
            allowed_roots,
            examples,
            nodes,
            dry_run=dry_run,
            audit=audit,
            run_id=run_id,
            now=now,
        )
    return run_legacy_lines_ai(
        core,
        fn_legacy,
        merchant,
        pending,
        examples,
        nodes,
        dry_run=dry_run,
        audit=audit,
        run_id=run_id,
        now=now,
    )


def classify_receipt_lines(
    core: Any,
    row: dict[str, Any],
    *,
    now: datetime,
    dry_run: bool = False,
    force_ai: bool = False,
    include_owner: bool = False,
    audit: Any = None,
    run_id: str = "",
) -> tuple[str, int]:
    """Classify target v2 receipt lines via deterministic rules, item memory, and v2 AI."""
    v2_raw = rules._parse_json_dict(row.get("receipt"))
    if not v2_raw:
        return "", 0
    v2 = policy.receipt_v2(v2_raw)
    targets = _target_lines(v2["lines"], force_ai=force_ai, include_owner=include_owner)
    if not targets:
        return "", 0
    nodes = taxonomy.load_nodes(core.store)
    catrules_rows = core.store.rows("catrules") if "catrules" in core.store.tables else ()
    lessons = core.store.rows("lessons")
    changed, pending, allowed_roots = _apply_line_rules(
        targets, row, catrules_rows, lessons, nodes, force_ai=force_ai
    )
    changed += _ai_classify_pending(
        core,
        row,
        v2,
        pending,
        allowed_roots,
        nodes,
        dry_run=dry_run,
        force_ai=force_ai,
        audit=audit,
        run_id=run_id,
        now=now,
    )
    if not changed:
        return "", 0
    rec_json = json.dumps(v2, ensure_ascii=False)
    if not dry_run and audit is not None and row.get("RowKey"):
        audit.write(
            run_id, "transactions", row["RowKey"], "categorize_lines", {"receipt": rec_json}, now
        )
    return rec_json, changed
