"""Structured-output completion helper with refusal handling and validation feedback."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, overload

from pydantic import BaseModel, ValidationError

from falousi import trace
from falousi.llm.refusal import ContentRefusedError, raise_if_refused


def validation_feedback_messages(
    raw_content: str, error: Exception, subject: str
) -> list[dict[str, str]]:
    """Build follow-up messages with XML validation errors for a self-correction retry."""
    return [
        {"role": "assistant", "content": raw_content},
        {
            "role": "user",
            "content": (
                f"The previous {subject} failed schema validation:\n"
                f"<validation_error>\n{error}\n</validation_error>\n"
                "Fix the invalid JSON fields and return only the schema-valid JSON."
            ),
        },
    ]


def _extract_raw_content(error: Exception) -> str:
    raw = getattr(error, "raw_response", None) or str(error)
    return str(raw)[:1500]


def _call_parse[TModel: BaseModel](
    client: Any,
    deployment: str,
    messages: list[dict[str, Any]],
    response_format: type[TModel],
    timeout: int,
    options: dict[str, Any],
) -> Any:
    return client.chat.completions.parse(
        model=deployment,
        messages=messages,
        response_format=response_format,
        timeout=timeout,
        **options,
    )


@overload
def parse_structured[TModel: BaseModel](
    client: Any,
    deployment: str,
    *,
    messages: list[dict[str, Any]],
    response_format: type[TModel],
    fallback: TModel,
    timeout: int = 20,
    max_retries: int = 0,
    raise_on_refusal: bool = False,
    on_usage: Callable[[Any], None] | None = None,
    subject: str = "response",
    **options: Any,
) -> TModel: ...


@overload
def parse_structured[TModel: BaseModel](
    client: Any,
    deployment: str,
    *,
    messages: list[dict[str, Any]],
    response_format: type[TModel],
    fallback: None = None,
    timeout: int = 20,
    max_retries: int = 0,
    raise_on_refusal: bool = False,
    on_usage: Callable[[Any], None] | None = None,
    subject: str = "response",
    **options: Any,
) -> TModel | None: ...


def _record_llm_issue(
    name: str,
    subject: str,
    attempt: int,
    error_class: str,
    *,
    fatal: bool = True,
    detail: str = "",
) -> None:
    with trace.step(name, "decision", input={"subject": subject, "attempt": attempt}) as sp:
        sp.fields["error_class"] = error_class
        sp.output = {"fatal": fatal, "detail": detail[:400]} if detail else {"fatal": fatal}
        if fatal:
            sp.error = error_class


def _handle_parse_exception(
    err: Exception,
    openai: Any,
    subject: str,
    attempt: int,
    raise_on_refusal: bool,
) -> bool:
    """Record trace telemetry for refusal/filter/length errors; return True to swallow."""
    if isinstance(err, ContentRefusedError):
        _record_llm_issue("llm_refused", subject, attempt, type(err).__name__)
        if raise_on_refusal:
            raise err
        return True
    if isinstance(err, openai.ContentFilterFinishReasonError):
        _record_llm_issue("llm_content_filter", subject, attempt, type(err).__name__)
        if raise_on_refusal:
            raise ContentRefusedError("Safety filter declined content.") from err
        return True
    if isinstance(err, openai.LengthFinishReasonError):
        _record_llm_issue("llm_length_limit", subject, attempt, type(err).__name__)
        return True
    if isinstance(err, openai.BadRequestError) and err.code == "content_filter":
        _record_llm_issue("llm_content_filter", subject, attempt, "content_filter")
        if raise_on_refusal:
            raise ContentRefusedError("Content filter blocked prompt.") from err
        return True
    return False


def parse_structured[TModel: BaseModel, TFallback](
    client: Any,
    deployment: str,
    *,
    messages: list[dict[str, Any]],
    response_format: type[TModel],
    fallback: TFallback | None = None,
    timeout: int = 20,
    max_retries: int = 0,
    raise_on_refusal: bool = False,
    on_usage: Callable[[Any], None] | None = None,
    subject: str = "response",
    **options: Any,
) -> TModel | TFallback | None:
    """Execute one structured-output chat call with refusal guard and validation retry."""
    import openai

    conversation = list(messages)
    for attempt in range(max_retries + 1):
        try:
            completion = _call_parse(
                client, deployment, conversation, response_format, timeout, options
            )
            raise_if_refused(completion)
        except (
            ContentRefusedError,
            openai.ContentFilterFinishReasonError,
            openai.LengthFinishReasonError,
            openai.BadRequestError,
        ) as err:
            if _handle_parse_exception(err, openai, subject, attempt, raise_on_refusal):
                return fallback
            raise
        except ValidationError as err:
            exhausted = attempt >= max_retries
            _record_llm_issue(
                "llm_validation_retry",
                subject,
                attempt,
                "ValidationError",
                fatal=exhausted,
                detail=str(err),
            )
            if exhausted:
                return fallback
            conversation.extend(
                validation_feedback_messages(_extract_raw_content(err), err, subject)
            )
            continue

        if on_usage and getattr(completion, "usage", None):
            on_usage(completion.usage)

        choices = getattr(completion, "choices", None) or ()
        parsed = getattr(choices[0].message, "parsed", None) if choices else None
        return parsed if parsed is not None else fallback

    return fallback
