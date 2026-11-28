"""LangGraph state and guardrail settings for category classification."""

from __future__ import annotations

from typing import Any, TypedDict

DEFAULT_CONFIDENCE_THRESHOLD = 0.70
DEFAULT_MAX_AUTO_SPLIT = 15
DEFAULT_RULE_SUGGEST_MIN = 3
MAX_VERIFY_RETRIES = 1
CANDIDATE_LEAVES_LIMIT = 6
SIBLINGS_PER_LEAF = 12


class CategorizeState(TypedDict, total=False):
    ctx: dict[str, Any]
    row: dict[str, Any]
    entry_features: dict[str, Any]
    rule_match: dict[str, Any] | None
    allowed_root_id: str
    evidence: dict[str, Any]
    decision: dict[str, Any]
    violations: list[str]
    verdict: str
    retries: int
    result: dict[str, Any]
    execution: list[str]


def guardrails_from_config(config: dict[str, Any] | None) -> dict[str, Any]:
    cfg = config or {}
    return {
        "confidence_threshold": float(
            cfg.get("cat_confidence_threshold") or DEFAULT_CONFIDENCE_THRESHOLD
        ),
        "max_auto_split": int(cfg.get("cat_max_auto_split") or DEFAULT_MAX_AUTO_SPLIT),
        "rule_suggest_min": int(cfg.get("cat_rule_suggest_min") or DEFAULT_RULE_SUGGEST_MIN),
    }
