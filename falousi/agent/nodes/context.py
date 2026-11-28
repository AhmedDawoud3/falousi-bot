"""Memory construction, prompt rendering, and closed chat/thread helper calls."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from falousi.agent import threads
from falousi.agent.schemas import ChatSummary, Guess, ThreadTitle
from falousi.agent.state import MEMORY_CHARS, MEMORY_LESSONS, SUMMARY_CHARS, WHERE
from falousi.domain import dates, policy
from falousi.llm.prompts import render_prompt
from falousi.llm.structured import parse_structured

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def guess_unlogged(
    client: Any,
    deployment: str,
    notes: Sequence[str],
    gap: Any,
    on_usage: Callable[[Any], None] | None = None,
) -> str:
    """Short closed suggestion for what unlogged money went on."""
    import openai

    prompt = render_prompt(PROMPTS_DIR, "guess_unlogged")
    try:
        parsed = parse_structured(
            client,
            deployment,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": f"{gap}: " + "، ".join(notes[:40])},
            ],
            response_format=Guess,
            fallback=None,
            timeout=10,
            on_usage=on_usage,
            subject="unlogged guess",
        )
    except openai.OpenAIError:
        return ""
    return parsed.guess.strip() if parsed else ""


def title_thread(
    client: Any,
    deployment: str,
    text: str,
    on_usage: Callable[[Any], None] | None = None,
) -> str:
    """Name a new thread from its first message."""
    import openai

    prompt = render_prompt(PROMPTS_DIR, "title_thread")
    try:
        parsed = parse_structured(
            client,
            deployment,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": text[:600]},
            ],
            response_format=ThreadTitle,
            fallback=None,
            timeout=10,
            on_usage=on_usage,
            subject="thread title",
        )
    except openai.OpenAIError:
        return ""
    return " ".join(parsed.title.split())[: threads.TITLE_CHARS] if parsed else ""


def summarize_chat(
    client: Any,
    deployment: str,
    earlier: str,
    turns: Sequence[tuple[str, str]],
    on_usage: Callable[[Any], None] | None = None,
) -> str:
    """Fold older chat turns into one concise memory summary."""
    import openai

    prompt = render_prompt(PROMPTS_DIR, "summarize_chat")
    data = {
        "earlier_summary": earlier,
        "messages": [{"role": role, "text": text[:600]} for role, text in turns],
    }
    try:
        parsed = parse_structured(
            client,
            deployment,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            response_format=ChatSummary,
            fallback=None,
            timeout=30,
            on_usage=on_usage,
            subject="chat summary",
        )
    except openai.OpenAIError:
        return ""
    return " ".join(parsed.summary.split())[:SUMMARY_CHARS] if parsed else ""


def render_run_instructions(store: Any, now: datetime, guide: str = "") -> str:
    """Render full system prompt for an agent/chat run including live owner memory."""
    profile = ((store.get("state", "config") or {}).get("profile") or "")[:MEMORY_CHARS]
    notes = "\n".join(f"- [{row['RowKey']}] {row['text']}" for row in store.rows("agentnotes"))[
        :MEMORY_CHARS
    ]
    lessons = "\n".join(
        f"- {line}"
        for line in policy.relevant_examples("", store.rows("lessons"), [], MEMORY_LESSONS)
    )
    return render_prompt(
        PROMPTS_DIR,
        "run_system",
        guide=guide,
        profile=profile or "(empty)",
        notes=notes or "(none)",
        lessons=lessons or "(none)",
        today=dates.local_date(now),
    )


def render_chat_guide(
    summary: str,
    receipt_id: str,
    receipt_minutes: int,
    source: str,
) -> str:
    """Render thread-specific chat instructions including summary/receipt/channel guidance."""
    return render_prompt(
        PROMPTS_DIR,
        "chat_system",
        summary=summary,
        receipt_id=receipt_id,
        receipt_minutes=receipt_minutes,
        where=WHERE.get(source, ""),
    )
