"""Detect model or safety-filter refusals on a raw LLM response."""

from __future__ import annotations

from typing import Any


class ContentRefusedError(Exception):
    """The model or safety filter declined to fulfill the request."""


def _is_refusal_choice(choice: Any) -> bool:
    if getattr(choice, "finish_reason", None) == "content_filter":
        return True
    message = getattr(choice, "message", None)
    return bool(getattr(message, "refusal", None))


def _is_refusal_metadata(raw: Any) -> bool:
    metadata = getattr(raw, "response_metadata", None) or {}
    extra = getattr(raw, "additional_kwargs", None) or {}
    return bool(
        metadata.get("stop_reason") == "refusal"
        or metadata.get("finish_reason") == "content_filter"
        or extra.get("refusal")
    )


def raise_if_refused(raw: Any) -> None:
    """Raise ContentRefusedError when an OpenAI completion or message declined."""
    if raw is None:
        return
    choices = getattr(raw, "choices", None) or ()
    if choices and _is_refusal_choice(choices[0]):
        raise ContentRefusedError("The model declined to generate this content.")
    if _is_refusal_metadata(raw):
        raise ContentRefusedError("The model declined to generate this content.")
