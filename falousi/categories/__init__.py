"""Category intelligence subpackage: taxonomy, deterministic rules, analytics, and LangGraph."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str | None]] = {
    "taxonomy": ("falousi.categories.taxonomy", None),
    "rules": ("falousi.categories.rules", None),
    "analytics": ("falousi.categories.analytics", None),
    "schemas": ("falousi.categories.schemas", None),
    "state": ("falousi.categories.state", None),
    "routing": ("falousi.categories.routing", None),
    "graph": ("falousi.categories.graph", None),
    "CategorizeDecision": ("falousi.categories.schemas", "CategorizeDecision"),
    "CategoryCommandOp": ("falousi.categories.schemas", "CategoryCommandOp"),
    "CategoryCommandPlan": ("falousi.categories.schemas", "CategoryCommandPlan"),
    "NewCategorySpec": ("falousi.categories.schemas", "NewCategorySpec"),
    "RuleSuggestionSpec": ("falousi.categories.schemas", "RuleSuggestionSpec"),
    "SplitChildSpec": ("falousi.categories.schemas", "SplitChildSpec"),
    "SplitPlan": ("falousi.categories.schemas", "SplitPlan"),
    "EntryReassignment": ("falousi.categories.schemas", "EntryReassignment"),
    "CategorizeState": ("falousi.categories.state", "CategorizeState"),
    "guardrails_from_config": ("falousi.categories.state", "guardrails_from_config"),
    "run_categorize_graph": ("falousi.categories.graph", "run_categorize_graph"),
    "categorize_batch": ("falousi.categories.graph", "categorize_batch"),
    "categorize_receipt_lines_v2": (
        "falousi.categories.nodes.apply",
        "categorize_receipt_lines_v2",
    ),
    "classify_receipt_lines": ("falousi.categories.line_classifier", "classify_receipt_lines"),
    "learn_receipt_lines": ("falousi.categories.line_classifier", "learn_receipt_lines"),
    "llm_decide_lines": ("falousi.categories.line_classifier", "llm_decide_lines"),
    "preview_category_command": ("falousi.categories.nodes.command", "preview_category_command"),
    "apply_category_command": ("falousi.categories.nodes.command", "apply_category_command"),
    "_simulate_command_preview": ("falousi.categories.nodes.command", "_simulate_command_preview"),
    "llm_decide_category": ("falousi.categories.nodes.llm_decide", "llm_decide_category"),
    "llm_plan_category_command": (
        "falousi.categories.nodes.command",
        "llm_plan_category_command",
    ),
}


def __getattr__(name: str) -> Any:
    entry = _EXPORTS.get(name)
    if entry is None:
        raise AttributeError(f"module 'falousi.categories' has no attribute {name!r}")
    module_name, attr_name = entry
    module = import_module(module_name)
    return module if attr_name is None else getattr(module, attr_name)
