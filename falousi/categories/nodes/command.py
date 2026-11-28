"""Natural-language category taxonomy command preview, execution, and LLM planner."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from falousi.categories import taxonomy
from falousi.categories.nodes.prepare import node_summary
from falousi.categories.schemas import CategoryCommandOp, CategoryCommandPlan
from falousi.domain import dates, policy
from falousi.llm.prompts import render_prompt
from falousi.llm.structured import parse_structured
from falousi.storage.audit import Audit
from falousi.storage.store import time_key

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def _preview_reparent(
    op: CategoryCommandOp,
    node: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    subtree: list[str],
) -> list[dict[str, str]]:
    parent = taxonomy.resolve_node(nodes, op.new_parent_id) if op.op == "reparent" else None
    prefix = f"{parent['canonical']} › " if parent else ""
    base_len = len(node["canonical"])
    return [
        {
            "id": nid,
            "before": nodes[nid]["canonical"],
            "after": prefix + node["name_ar"] + nodes[nid]["canonical"][base_len:],
        }
        for nid in subtree
    ]


def _preview_merge(
    op: CategoryCommandOp,
    node: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    _subtree: list[str],
) -> list[dict[str, str]]:
    tgt = taxonomy.resolve_node(nodes, op.into_id)
    return (
        [{"id": node["id"], "before": node["canonical"], "after": tgt["canonical"]}] if tgt else []
    )


def _preview_rename(
    op: CategoryCommandOp,
    node: dict[str, Any],
    _nodes: dict[str, dict[str, Any]],
    _subtree: list[str],
) -> list[dict[str, str]]:
    prefix = f"{node['parent']} › " if node["parent"] else ""
    return [
        {
            "id": node["id"],
            "before": node["canonical"],
            "after": prefix + (op.name_ar or node["name_ar"]),
        }
    ]


def _preview_simple(
    after_label: Callable[[dict[str, Any]], str],
) -> Callable[..., list[dict[str, str]]]:
    return lambda _op, node, _nodes, _subtree: [
        {"id": node["id"], "before": node["canonical"], "after": after_label(node)}
    ]


_PREVIEW_DISPATCH: dict[str, Callable[..., list[dict[str, str]]]] = {
    "promote": _preview_reparent,
    "reparent": _preview_reparent,
    "merge": _preview_merge,
    "rename": _preview_rename,
    "delete": _preview_simple(lambda _n: "(uncategorized)"),
    "pin": _preview_simple(lambda n: f"{n['canonical']} [pinned]"),
}


def _preview_op_changes(
    op: CategoryCommandOp,
    node: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    subtree: list[str],
) -> list[dict[str, str]]:
    fn = _PREVIEW_DISPATCH.get(op.op)
    return fn(op, node, nodes, subtree) if fn else []


def _simulate_command_preview(
    ops: Sequence[CategoryCommandOp],
    nodes: dict[str, dict[str, Any]],
    txs: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    affected: set[str] = set()
    before_after: list[dict[str, str]] = []
    warnings: list[str] = []
    for op in ops:
        node = taxonomy.resolve_node(nodes, op.target_id)
        if not node:
            warnings.append(f"Unknown category: {op.target_id}")
            continue
        subtree = [nid for nid in nodes if taxonomy.is_descendant(nodes, nid, node["id"])]
        for tx in txs:
            if tx.get("category_id") in subtree or policy.in_category(
                tx.get("category", ""), node["canonical"]
            ):
                affected.add(tx["RowKey"])
        before_after.extend(_preview_op_changes(op, node, nodes, subtree))
    return {"affected_entries": len(affected), "before_after": before_after, "warnings": warnings}


def _invoke_command_planner(
    core: Any,
    instruction: str,
    nodes: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    payload = {
        "instruction": str(instruction or "")[:400],
        "tree": [node_summary(n, {}) for n in sorted(nodes.values(), key=lambda x: x["canonical"])],
    }
    fn = getattr(core, "_plan_category_command", None) or core._tidy_categories
    if not fn:
        return None
    try:
        raw = fn(payload)
    except TypeError:
        raw = fn(tree=[(n["canonical"], 0) for n in nodes.values()])
    if isinstance(raw, BaseModel):
        return raw.model_dump()
    return raw if isinstance(raw, dict) else None


def preview_category_command(core: Any, instruction: str, *, now: datetime) -> dict[str, Any]:
    """Parse an owner NL taxonomy instruction and return a validated dry-run diff."""
    _ = now
    nodes = taxonomy.load_nodes(core.store)
    txs = core.store.rows("transactions", "deleted eq false")
    raw = _invoke_command_planner(core, instruction, nodes) or {"summary": "", "operations": []}
    plan = CategoryCommandPlan.model_validate(raw)
    sim = _simulate_command_preview(plan.operations, nodes, txs)
    return {
        "summary": plan.summary,
        "operations": [op.model_dump() for op in plan.operations],
        **sim,
    }


def _exec_move(
    core: Any,
    audit: Audit,
    run_id: str,
    op: CategoryCommandOp,
    nodes: dict[str, dict[str, Any]],
    node: dict[str, Any],
    now: datetime,
) -> None:
    pin_flag = True if op.pin is None else op.pin
    parent = taxonomy.resolve_node(nodes, op.new_parent_id) if op.op == "reparent" else None
    taxonomy.move_node(
        core.store,
        audit,
        run_id,
        node["id"],
        parent["id"] if parent else "",
        pinned=pin_flag,
        now=now,
    )


def _exec_merge(
    core: Any,
    audit: Audit,
    run_id: str,
    op: CategoryCommandOp,
    nodes: dict[str, dict[str, Any]],
    node: dict[str, Any],
    now: datetime,
) -> None:
    tgt = taxonomy.resolve_node(nodes, op.into_id)
    if tgt:
        taxonomy.merge_nodes(core.store, audit, run_id, node["id"], tgt["id"], now=now)


def _exec_rename(
    core: Any,
    audit: Audit,
    run_id: str,
    op: CategoryCommandOp,
    _nodes: dict[str, dict[str, Any]],
    node: dict[str, Any],
    now: datetime,
) -> None:
    pin_flag = op.pin if op.op == "rename" else (True if op.pin is None else op.pin)
    taxonomy.rename_node(
        core.store,
        audit,
        run_id,
        node["id"],
        name_en=op.name_en or None,
        name_ar=op.name_ar or None,
        pinned=pin_flag,
        now=now,
    )


def _exec_delete(
    core: Any,
    audit: Audit,
    run_id: str,
    _op: CategoryCommandOp,
    _nodes: dict[str, dict[str, Any]],
    node: dict[str, Any],
    now: datetime,
) -> None:
    taxonomy.delete_node(core.store, audit, run_id, node["id"], now=now)


_EXEC_DISPATCH: dict[str, Callable[..., None]] = {
    "promote": _exec_move,
    "reparent": _exec_move,
    "merge": _exec_merge,
    "rename": _exec_rename,
    "pin": _exec_rename,
    "delete": _exec_delete,
}


def _execute_command_op(
    core: Any,
    audit: Audit,
    run_id: str,
    op: CategoryCommandOp,
    nodes: dict[str, dict[str, Any]],
    node: dict[str, Any],
    now: datetime,
) -> None:
    fn = _EXEC_DISPATCH.get(op.op)
    if fn:
        fn(core, audit, run_id, op, nodes, node, now)


def apply_category_command(
    core: Any,
    operations: Sequence[dict[str, Any] | CategoryCommandOp],
    *,
    now: datetime,
) -> dict[str, Any]:
    """Execute validated taxonomy command operations inside a single undoable Audit run."""
    run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    audit = Audit(core.store)
    applied = 0
    for raw_op in operations:
        op = CategoryCommandOp.model_validate(raw_op)
        nodes = taxonomy.load_nodes(core.store)
        node = taxonomy.resolve_node(nodes, op.target_id)
        if not node:
            continue
        _execute_command_op(core, audit, run_id, op, nodes, node, now)
        applied += 1
    core.bust_caches()
    return {"applied": applied, "undo": {"run_id": run_id, "changes": applied} if applied else None}


def llm_plan_category_command(
    client: Any,
    deployment: str,
    payload: dict[str, Any],
    *,
    on_usage: Callable[[Any], None] | None = None,
) -> dict[str, Any] | None:
    """Closed Foundry LLM call translating an owner NL instruction into CategoryCommandPlan."""
    prompt = render_prompt(PROMPTS_DIR, "command")
    try:
        parsed = parse_structured(
            client,
            deployment,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_format=CategoryCommandPlan,
            fallback=None,
            timeout=20,
            on_usage=on_usage,
            subject="category command plan",
        )
    except Exception:
        return None
    return parsed.model_dump() if parsed is not None else None
