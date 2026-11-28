"""Foundry client construction, model configuration, and traced execution helpers."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from typing import Any

from falousi import trace
from falousi.llm import usage


@dataclass(frozen=True)
class FoundryConfig:
    """Resolved Microsoft Foundry endpoints and deployment names."""

    base_url: str
    api_key: str
    parse_deployment: str
    analysis_deployment: str = ""
    vision_deployment: str = ""
    translate_deployment: str = ""

    @classmethod
    def from_env(cls) -> FoundryConfig:
        parse_dep = os.environ["PARSE_DEPLOYMENT"]
        return cls(
            base_url=os.environ["FOUNDRY_BASE_URL"],
            api_key=os.environ["FOUNDRY_API_KEY"],
            parse_deployment=parse_dep,
            analysis_deployment=os.environ.get("ANALYSIS_DEPLOYMENT", ""),
            vision_deployment=os.environ.get("VISION_DEPLOYMENT", ""),
            translate_deployment=os.environ.get("TRANSLATE_DEPLOYMENT") or parse_dep,
        )


def build_lazy_client(http: Any, base_url: str, api_key: str) -> tuple[Callable[[], Any], Any]:
    """Return `(client_factory, lazy_proxy)` so `openai` is imported only on first LLM call."""

    @cache
    def foundry() -> Any:
        import openai

        return openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            max_retries=1,
            http_client=http,
        )

    class _LazyClient:
        def __getattr__(self, name: str) -> Any:
            return getattr(foundry(), name)

    return foundry, _LazyClient()


def count_usage(store: Any, deployment: str) -> Callable[[Any], None]:
    """Return an `on_usage` callback that records model spend for `deployment`."""

    def _record(spent: Any) -> None:
        usage.record(store, datetime.now(UTC), deployment, spent)

    return _record


def tracked_step[T](
    name: str,
    model: str,
    meta: Any,
    call: Callable[[], T],
    *,
    is_unknown: Callable[[T], bool] | None = None,
) -> T:
    """Run one traced model call; unparseable outputs are flagged for owner review."""
    with trace.step(name, "model", input=meta, deployment=model) as step:
        output = call()
        step.output = output
        if is_unknown and is_unknown(output):
            trace.flag("unknown")
        return output
