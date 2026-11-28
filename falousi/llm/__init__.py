"""Shared LLM infrastructure (lazy exports to preserve Azure Functions cold start)."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS = {
    "prompts": ("falousi.llm.prompts", None),
    "refusal": ("falousi.llm.refusal", None),
    "factory": ("falousi.llm.factory", None),
    "structured": ("falousi.llm.structured", None),
    "usage": ("falousi.llm.usage", None),
    "translate": ("falousi.llm.translate", None),
    "ContentRefusedError": ("falousi.llm.refusal", "ContentRefusedError"),
    "FoundryConfig": ("falousi.llm.factory", "FoundryConfig"),
    "parse_structured": ("falousi.llm.structured", "parse_structured"),
    "render_prompt": ("falousi.llm.prompts", "render_prompt"),
    "render_text": ("falousi.llm.prompts", "render_text"),
}


def __getattr__(name: str) -> Any:
    entry = _EXPORTS.get(name)
    if entry is None:
        raise AttributeError(f"module 'falousi.llm' has no attribute {name!r}")
    module_name, attr_name = entry
    module = import_module(module_name)
    return module if attr_name is None else getattr(module, attr_name)
