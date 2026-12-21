"""Deterministic rule matching node."""

from __future__ import annotations

from typing import Any

from falousi import trace
from falousi.categories import rules
from falousi.categories.state import CategorizeState


def match_rules(state: CategorizeState) -> dict[str, Any]:
    ctx = state["ctx"]
    row = state["row"]
    exec_log = [*state.get("execution", []), "match_rules"]
    force_ai = bool(ctx.get("force_ai"))
    with trace.graph_node("match_rules", {"note": row.get("note", ""), "force_ai": force_ai}) as sp:
        if force_ai:
            sp.output = {"match": None}
            return {"rule_match": None, "allowed_root_id": "", "execution": exec_log}
        match = rules.evaluate_rules(
            row,
            ctx["rules"],
            merchants=ctx["merchants"],
            lessons=ctx["lessons"],
            nodes_by_id=ctx["nodes"],
        )
        match_dict = (
            {
                "rule_id": match.rule_id,
                "scope": match.scope,
                "target_category_id": match.target_category_id,
                "target_path": match.target_path,
                "reason": match.reason,
            }
            if match
            else None
        )
        allowed_root = match.target_category_id if (match and match.scope == "subtree") else ""
        sp.output = match_dict
        return {"rule_match": match_dict, "allowed_root_id": allowed_root, "execution": exec_log}
