"""LangGraph workflow compiler and runner for entry memory enrichment."""

from __future__ import annotations

from datetime import datetime
from functools import cache
from typing import Any, cast

from falousi import trace
from falousi.categories import taxonomy
from falousi.memory.migrate import merge_missing_legacy
from falousi.memory.nodes.apply import apply_or_propose
from falousi.memory.nodes.gather import gather_signals
from falousi.memory.nodes.match import match_memories
from falousi.memory.nodes.retrieve import retrieve_similar
from falousi.memory.nodes.suggest import suggest_fields
from falousi.memory.nodes.verify import verify_suggestion
from falousi.memory.routing import route_after_match, route_after_verify
from falousi.memory.state import MemoryState
from falousi.storage.store import PARTITIONS


@cache
def _compile_memory_graph() -> Any:
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(cast(Any, MemoryState))
    for name, fn in (
        ("gather_signals", gather_signals),
        ("match_memories", match_memories),
        ("retrieve_similar", retrieve_similar),
        ("suggest_fields", suggest_fields),
        ("verify_suggestion", verify_suggestion),
        ("apply_or_propose", apply_or_propose),
    ):
        builder.add_node(name, fn)
    builder.add_edge(START, "gather_signals")
    builder.add_edge("gather_signals", "match_memories")
    builder.add_conditional_edges(
        "match_memories",
        route_after_match,
        {"explicit_full_hit": "apply_or_propose", "needs_suggestion": "retrieve_similar"},
    )
    builder.add_edge("retrieve_similar", "suggest_fields")
    builder.add_edge("suggest_fields", "verify_suggestion")
    builder.add_conditional_edges(
        "verify_suggestion",
        route_after_verify,
        {"retry": "suggest_fields", "done": "apply_or_propose"},
    )
    builder.add_edge("apply_or_propose", END)
    return builder.compile()


def _has_table(store: Any, name: str) -> bool:
    if name not in PARTITIONS:
        return False
    tables = getattr(store, "tables", None)
    return True if tables is None else name in tables


def _build_context(
    core: Any,
    row: dict[str, Any],
    *,
    now: datetime,
    dry_run: bool,
    force_ai: bool,
) -> dict[str, Any]:
    store = core.store
    merchants = store.rows("merchants") if _has_table(store, "merchants") else []
    stored_memories = store.rows("memories") if _has_table(store, "memories") else []
    memories = [*stored_memories, *merge_missing_legacy(stored_memories, merchants)]
    nodes = taxonomy.load_nodes(store) if _has_table(store, "categories") else {}
    txs = store.rows("transactions", "deleted eq false")
    query = f"{row.get('note') or ''} {row.get('merchant') or ''}".strip()
    examples_fn = getattr(core, "examples", None)
    examples = examples_fn(query, only_matching=True) if (not force_ai and examples_fn) else []
    return {
        "core": core,
        "now": now,
        "dry_run": dry_run,
        "force_ai": force_ai,
        "merchants": merchants,
        "memories": memories,
        "memories_merged": True,
        "nodes": nodes,
        "transactions": txs,
        "examples": examples,
    }


def run_memory_graph(
    core: Any,
    row: dict[str, Any],
    *,
    now: datetime,
    dry_run: bool = False,
    force_ai: bool = False,
) -> dict[str, Any]:
    """Execute the LangGraph memory enrichment workflow for one transaction row."""
    compiled = _compile_memory_graph()
    topology = trace.graph_topology(compiled)
    ctx = _build_context(core, row, now=now, dry_run=dry_run, force_ai=force_ai)
    with trace.step(
        "memory_graph",
        "graph",
        input={"row_key": row.get("RowKey", ""), "note": row.get("note", "")},
    ) as sp:
        final = compiled.invoke({"ctx": ctx, "row": row, "execution": []})
        res = dict(final.get("result") or {})
        execution = list(final.get("execution") or [])
        res.setdefault("execution", execution)
        sp.fields["graph"] = topology | {"execution": execution}
        sp.output = res
        return res
