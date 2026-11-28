"""Coach & Chat agent package (lazy PEP 562 facade preserving clean layering & cold start)."""

from __future__ import annotations

from importlib import import_module
from typing import Any

from falousi.agent import state
from falousi.agent.state import (
    ALERTS_PER_DAY,
    CHAT_MAX_STEPS,
    CHAT_SECONDS,
    CHAT_SHOWN,
    CHAT_TURNS,
    DAILY_HOUR,
    JOBS,
    MEMORY_CHARS,
    MEMORY_LESSONS,
    MODEL_TIMEOUT_SECONDS,
    NEARBY_ROWS,
    RECEIPT_MINUTES,
    RECENT_RUNS,
    SENT_JOBS,
    SUMMARY_CALLS,
    SUMMARY_CHARS,
    SUMMARY_MESSAGES,
    SUMMARY_OVERLAP,
    WEEKLY_DAY,
    WHERE,
)

_EXPORTS: dict[str, tuple[str, str | None]] = {
    "followups": ("falousi.agent.followups", None),
    "proposals": ("falousi.agent.proposals", None),
    "schemas": ("falousi.agent.schemas", None),
    "threads": ("falousi.agent.threads", None),
    "tools": ("falousi.agent.tools", None),
    "graph": ("falousi.agent.graph", None),
    "service": ("falousi.agent.service", None),
    "Agent": ("falousi.agent.service", "Agent"),
    "ChatSummary": ("falousi.agent.schemas", "ChatSummary"),
    "Guess": ("falousi.agent.schemas", "Guess"),
    "ThreadTitle": ("falousi.agent.schemas", "ThreadTitle"),
    "guess_unlogged": ("falousi.agent.nodes.context", "guess_unlogged"),
    "summarize_chat": ("falousi.agent.nodes.context", "summarize_chat"),
    "title_thread": ("falousi.agent.nodes.context", "title_thread"),
    "CHAT_TOOLS": ("falousi.agent.tools", "CHAT_TOOLS"),
    "INCOME_TOOLS": ("falousi.agent.tools", "INCOME_TOOLS"),
    "READ_TOOLS": ("falousi.agent.tools", "READ_TOOLS"),
    "WRITE_TOOLS": ("falousi.agent.tools", "WRITE_TOOLS"),
    "Guard": ("falousi.agent.tools", "Guard"),
    "Toolbox": ("falousi.agent.tools", "Toolbox"),
}

__all__ = [
    "ALERTS_PER_DAY",
    "CHAT_MAX_STEPS",
    "CHAT_SECONDS",
    "CHAT_SHOWN",
    "CHAT_TURNS",
    "DAILY_HOUR",
    "JOBS",
    "MEMORY_CHARS",
    "MEMORY_LESSONS",
    "MODEL_TIMEOUT_SECONDS",
    "NEARBY_ROWS",
    "RECEIPT_MINUTES",
    "RECENT_RUNS",
    "SENT_JOBS",
    "SUMMARY_CALLS",
    "SUMMARY_CHARS",
    "SUMMARY_MESSAGES",
    "SUMMARY_OVERLAP",
    "WEEKLY_DAY",
    "WHERE",
    "state",
]


def __getattr__(name: str) -> Any:
    entry = _EXPORTS.get(name)
    if entry is None:
        raise AttributeError(f"module 'falousi.agent' has no attribute {name!r}")
    module_name, attr_name = entry
    module = import_module(module_name)
    return module if attr_name is None else getattr(module, attr_name)
