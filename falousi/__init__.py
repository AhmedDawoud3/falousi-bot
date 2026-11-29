"""Lazy package facade (PEP 562) keeping cold start free of heavy imports."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_SUBMODULES = {
    "domain": "falousi.domain",
    "money": "falousi.domain.money",
    "dates": "falousi.domain.dates",
    "investments": "falousi.domain.investments",
    "prices": "falousi.domain.prices",
    "messages": "falousi.domain.messages",
    "receipts": "falousi.domain.receipts",
    "policy": "falousi.domain.policy",
    "sms_rules": "falousi.domain.sms_rules",
    "merchants": "falousi.domain.merchants",
    "balances": "falousi.domain.balances",
    "examples": "falousi.domain.examples",
    "storage": "falousi.storage",
    "store": "falousi.storage.store",
    "users": "falousi.storage.users",
    "tables": "falousi.storage.tables",
    "audit": "falousi.storage.audit",
    "export": "falousi.storage.export",
    "runtime": "falousi.runtime",
    "net": "falousi.runtime.net",
    "trace": "falousi.trace",
    "telegram": "falousi.telegram",
    "llm": "falousi.llm",
    "capture": "falousi.capture",
    "categories": "falousi.categories",
    "categorizer": "falousi.categories",
    "taxonomy": "falousi.categories.taxonomy",
    "catrules": "falousi.categories.rules",
    "cat_analytics": "falousi.categories.analytics",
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
    "transcribe": "falousi.capture.transcribe",
    "planner": "falousi.planner",
}


def __getattr__(name: str) -> Any:
    target = _SUBMODULES.get(name)
    if target is not None:
        return import_module(target)
    raise AttributeError(f"module 'falousi' has no attribute {name!r}")
