"""Lazy package facade for deterministic memory rules and legacy migration."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "AMOUNT_TOLERANCE_PT": ("falousi.memory.rules", "AMOUNT_TOLERANCE_PT"),
    "TIME_WINDOWS": ("falousi.memory.rules", "TIME_WINDOWS"),
    "VALID_KINDS": ("falousi.memory.rules", "VALID_KINDS"),
    "MemoryMatch": ("falousi.memory.rules", "MemoryMatch"),
    "day_type_of": ("falousi.memory.rules", "day_type_of"),
    "evaluate_memory_rules": ("falousi.memory.rules", "evaluate_memory_rules"),
    "matches_amount": ("falousi.memory.rules", "matches_amount"),
    "matches_time_window": ("falousi.memory.rules", "matches_time_window"),
    "new_memory_id": ("falousi.memory.rules", "new_memory_id"),
    "time_bucket": ("falousi.memory.rules", "time_bucket"),
    "legacy_merchant_memories": ("falousi.memory.migrate", "legacy_merchant_memories"),
    "merge_missing_legacy": ("falousi.memory.migrate", "merge_missing_legacy"),
    "llm_suggest_memory": ("falousi.memory.nodes.suggest", "llm_suggest_memory"),
    "run_memory_graph": ("falousi.memory.graph", "run_memory_graph"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    return getattr(import_module(module_name), attr_name)
