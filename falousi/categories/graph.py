"""LangGraph workflow compiler and runner for entry categorization."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from functools import cache
from typing import Any, cast
from uuid import uuid4

from falousi import trace
from falousi.categories import taxonomy
from falousi.categories.nodes.apply import commit, queue_review
from falousi.categories.nodes.critique import verify_guardrails
from falousi.categories.nodes.deterministic import match_rules
from falousi.categories.nodes.llm_decide import decide_action
from falousi.categories.nodes.prepare import extract_context, retrieve_evidence
from falousi.categories.routing import route_after_rules, route_after_verify
from falousi.categories.state import CategorizeState, guardrails_from_config
from falousi.domain import dates
from falousi.storage.audit import Audit
from falousi.storage.parallel import run_parallel
from falousi.storage.store import time_key


@cache
def _compile_graph() -> Any:
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(cast(Any, CategorizeState))
    for name, fn in (
        ("extract_context", extract_context),
        ("match_rules", match_rules),
        ("retrieve_evidence", retrieve_evidence),
        ("decide_action", decide_action),
        ("verify_guardrails", verify_guardrails),
        ("commit", commit),
        ("queue_review", queue_review),
    ):
        builder.add_node(name, fn)
    builder.add_edge(START, "extract_context")
    builder.add_edge("extract_context", "match_rules")
    builder.add_conditional_edges(
        "match_rules",
        route_after_rules,
        {"exact_rule": "commit", "needs_ai": "retrieve_evidence"},
    )
    builder.add_edge("retrieve_evidence", "decide_action")
    builder.add_edge("decide_action", "verify_guardrails")
    builder.add_conditional_edges(
        "verify_guardrails",
        route_after_verify,
        {"retry": "decide_action", "valid": "commit", "propose": "queue_review"},
    )
    builder.add_edge("commit", END)
    builder.add_edge("queue_review", END)
    return builder.compile()


def _preload_categorize_context(core: Any) -> dict[str, Any]:
    store = core.store
    tasks: dict[str, Any] = {
        "config": lambda: store.get("state", "config"),
        "categories": lambda: store.rows("categories"),
        "transactions": lambda: store.rows("transactions", "deleted eq false"),
        "lessons": lambda: store.rows("lessons"),
        "open_proposals": lambda: store.rows("proposals", "status eq 'open'"),
    }
    if "catrules" in store.tables:
        tasks["rules"] = lambda: store.rows("catrules")
    if "merchants" in store.tables:
        tasks["merchants"] = lambda: store.rows("merchants")
    loaded = run_parallel(tasks)
    config = loaded["config"] or {"monthly_budget_pt": core.settings.budget_default_pt}
    return {
        "config": config,
        "nodes": taxonomy.load_nodes(store),
        "transactions": loaded["transactions"],
        "rules": loaded.get("rules", []),
        "merchants": loaded.get("merchants", []),
        "lessons": loaded["lessons"],
        "open_proposals": loaded["open_proposals"],
    }


def run_categorize_graph(
    core: Any,
    row: dict[str, Any],
    *,
    now: datetime,
    dry_run: bool = False,
    force_ai: bool = False,
    audit: Audit | None = None,
    run_id: str | None = None,
    preloaded: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute the LangGraph categorization pipeline for one row and emit trace metadata."""
    compiled = _compile_graph()
    topology = trace.graph_topology(compiled)
    data = preloaded if preloaded is not None else _preload_categorize_context(core)
    query = f"{row.get('note') or ''} {row.get('merchant') or ''}".strip()
    examples = [] if force_ai else core.examples(query, only_matching=True)
    ctx: dict[str, Any] = {
        "core": core,
        "now": now,
        "dry_run": dry_run,
        "force_ai": force_ai,
        "audit": audit,
        "run_id": run_id or time_key(dates.epoch_ms(now), uuid4().hex[:8]),
        "nodes": data["nodes"],
        "transactions": data["transactions"],
        "rules": data["rules"],
        "merchants": data["merchants"],
        "lessons": data["lessons"],
        "open_proposals": data["open_proposals"],
        "examples": examples,
        "guardrails": guardrails_from_config(data["config"]),
    }
    with trace.step(
        "categorize_graph",
        "graph",
        input={"row_key": row.get("RowKey", ""), "note": row.get("note", "")},
    ) as sp:
        final = compiled.invoke({"ctx": ctx, "row": row, "execution": []})
        res = dict(final.get("result") or {})
        sp.fields["graph"] = topology | {"execution": final.get("execution", [])}
        sp.output = res
        return res


def categorize_batch(
    core: Any,
    rows: Sequence[dict[str, Any]],
    *,
    now: datetime,
    dry_run: bool = False,
    include_owner: bool = False,
    force_ai: bool = False,
) -> dict[str, Any]:
    """Run LangGraph sequentially across rows and receipt lines inside one undoable Audit run."""
    from falousi.categories.line_classifier import classify_receipt_lines

    run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
    audit = Audit(core.store)
    preloaded = _preload_categorize_context(core) if rows else None
    results: list[dict[str, Any]] = []
    changed = 0
    with trace.system_writes():
        for row in rows:
            row_changed = False
            res: dict[str, Any] = {}
            if include_owner or row.get("category_source") != "owner":
                res = run_categorize_graph(
                    core,
                    row,
                    now=now,
                    dry_run=dry_run,
                    force_ai=force_ai,
                    audit=audit,
                    run_id=run_id,
                    preloaded=preloaded,
                )
                if not dry_run and preloaded is not None:
                    if res.get("action") in ("create_category", "split_leaf"):
                        preloaded["nodes"] = taxonomy.load_nodes(core.store)
                    if res.get("proposal_id") or res.get("rule_suggestion_id"):
                        preloaded["open_proposals"] = core.store.rows(
                            "proposals", "status eq 'open'"
                        )
                if not res.get("needs_review") and (res.get("category_id") or res.get("category")):
                    row_changed = True
            lines_changed = 0
            if row.get("receipt"):
                fresh = core.store.get("transactions", row["RowKey"]) or row
                _, lines_changed = classify_receipt_lines(
                    core,
                    fresh,
                    now=now,
                    dry_run=dry_run,
                    force_ai=force_ai,
                    include_owner=include_owner,
                    audit=audit,
                    run_id=run_id,
                )
                if lines_changed > 0:
                    row_changed = True
            if res or lines_changed:
                results.append(
                    {
                        "row_key": row["RowKey"],
                        "note": row.get("note", ""),
                        "lines_updated": lines_changed,
                    }
                    | res
                )
            if row_changed:
                changed += 1
    return {
        "count": changed,
        "total": len(results),
        "dry_run": dry_run,
        "results": results,
        "undo": {"run_id": run_id, "changes": changed} if (changed and not dry_run) else None,
    }
