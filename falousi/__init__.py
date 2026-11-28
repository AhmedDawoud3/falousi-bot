"""Lazy package facade (PEP 562) keeping cold start free of heavy imports."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_SUBMODULES = {
    "llm": "falousi.llm",
    "capture": "falousi.capture",
    "categories": "falousi.categories",
    "categorizer": "falousi.categories",
    "taxonomy": "falousi.categories.taxonomy",
    "catrules": "falousi.categories.rules",
    "cat_analytics": "falousi.categories.analytics",
    "store": "falousi.store",
    "trace": "falousi.trace",
    "telegram": "falousi.telegram",
    "api": "falousi.api",
    "webapi": "falousi.api",
    "auth": "falousi.api.auth",
    "core": "falousi.core",
    "agent": "falousi.agent",
    "tools": "falousi.agent.tools",
    "threads": "falousi.agent.threads",
    "proposals": "falousi.agent.proposals",
    "followups": "falousi.agent.followups",
    "parser": "falousi.capture.parser",
    "readers": "falousi.capture.readers",
    "imports": "falousi.capture.imports",
    "translate": "falousi.llm.translate",
    "usage": "falousi.llm.usage",
    "export": "falousi.export",
    "transcribe": "falousi.capture.transcribe",
    "planner": "falousi.planner",
    "policy": "falousi.policy",
    "receipts": "falousi.receipts",
    "sms_rules": "falousi.sms_rules",
}


def __getattr__(name: str) -> Any:
    target = _SUBMODULES.get(name)
    if target is not None:
        return import_module(target)
    raise AttributeError(f"module 'falousi' has no attribute {name!r}")
