"""LangGraph state and guardrail constants for entry memory enrichment."""

from __future__ import annotations

from typing import Any, TypedDict

AUTO_APPLY_CONFIDENCE = 0.80
MAX_VERIFY_RETRIES = 1
SIMILAR_ENTRIES_LIMIT = 10
AMOUNT_SIMILARITY_RATIO = 0.20
AMOUNT_SIMILARITY_MIN_PT = 200
CATEGORIZABLE_KINDS = frozenset({"free", "fixed", "goal", "refund"})


class MemoryState(TypedDict, total=False):
    ctx: dict[str, Any]
    row: dict[str, Any]
    signals: dict[str, Any]
    rule_match: dict[str, Any] | None
    evidence: dict[str, Any]
    suggestion: dict[str, Any]
    violations: list[str]
    verdict: str
    retries: int
    error: str
    result: dict[str, Any]
    execution: list[str]
