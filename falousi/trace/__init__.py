"""Request traces for the owner: one tree of steps per request with secret scrubbing."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from falousi.trace.models import (
    CASES,
    CONTAINER,
    DATA_URL,
    FLAGS,
    KEPT_HEADERS,
    MAX_CORRECTIONS_CHARS,
    MAX_TEXT,
    MAX_WRITES,
    PARTITION,
    SCAN_LIMIT,
    SECRET_SETTINGS,
    SOURCES,
    TABLE,
    TEXT_TYPES,
    TRACE_ID,
    Media,
    Span,
    Trace,
)
from falousi.trace.sink import Sink, connect
from falousi.trace.stats import _walk, body, graph_topology, headers, percentile, stats

log = logging.getLogger(__name__)
_trace: ContextVar[Trace | None] = ContextVar("trace", default=None)
_span: ContextVar[Span | None] = ContextVar("span", default=None)


@contextmanager
def request(
    sink: Any,
    source: str,
    name: str,
    input: Any = None,
    parent: str = "",
    offload: Callable[[dict[str, Any]], bool] | None = None,
    timing: dict[str, Any] | None = None,
) -> Generator[Trace]:
    """Trace scope saved after the request finishes when worth_saving()."""
    traced = Trace(source, name, parent)
    if sink is None:
        yield traced
        return
    traced.root.input = input
    tokens = _trace.set(traced), _span.set(traced.root)
    try:
        yield traced
    except BaseException as error:
        traced.root.error = type(error).__name__
        raise
    finally:
        traced.root.ms = traced.now_ms()
        _span.reset(tokens[1])
        _trace.reset(tokens[0])
        if traced.worth_saving():
            started = time.perf_counter_ns()
            try:
                slow_threshold = getattr(sink, "SLOW_SAVE_MS", 100.0)
                queued = False
                if (
                    offload is not None
                    and not traced.outsider
                    and getattr(sink, "last_save_ms", 0.0) > slow_threshold
                ):
                    prepared = sink.prepare(traced)
                    payload = sink.offload_payload(prepared)
                    if payload is not None and offload(payload):
                        took = round((time.perf_counter_ns() - started) / 1_000_000, 2)
                        queued = True
                    else:
                        took = sink.write_prepared(prepared)
                else:
                    took = sink.save(traced)
                elapsed_ms = (
                    took
                    if isinstance(took, (int, float))
                    else round((time.perf_counter_ns() - started) / 1_000_000, 2)
                )
                if timing is not None:
                    timing.update({"ms": elapsed_ms, "queued": queued})
            except Exception as error:
                log.error("trace save failed: %s", type(error).__name__)


@contextmanager
def step(name: str, kind: str = "step", input: Any = None, **fields: Any) -> Generator[Span]:
    """A child trace step recording timing and error class."""
    traced, parent = _trace.get(), _span.get()
    span = Span(name, kind, fields, traced.now_ms() if traced else 0)
    span.input = input
    if traced is None or parent is None:
        yield span
        return
    parent.children.append(span)
    token = _span.set(span)
    try:
        yield span
    except BaseException as error:
        span.error = type(error).__name__
        raise
    finally:
        span.ms = traced.now_ms() - span.start
        _span.reset(token)


def write(table: str, row: str, action: str, fields: dict[str, Any] | None = None) -> None:
    traced, parent = _trace.get(), _span.get()
    if traced is None or parent is None:
        return
    traced.writes.append(f"{table}/{row}")
    span = Span(f"{action} {table}/{row}", "write", {}, traced.now_ms())
    span.input, span.ms = fields, 0
    parent.children.append(span)


def cost(deployment: str, tokens_in: int, tokens_out: int, usd: float) -> None:
    traced, span = _trace.get(), _span.get()
    if traced is None or span is None:
        return
    traced.usd += usd
    traced.models.add(deployment)
    for key, value in (("tokens_in", tokens_in), ("tokens_out", tokens_out), ("usd", usd)):
        span.fields[key] = span.fields.get(key, 0) + value
    span.fields["model"] = deployment


def flag(name: str) -> None:
    """Flag the active trace."""
    traced = _trace.get()
    if traced is not None:
        traced.flags.add(name)


def mark(trace_id: str | None, flag_name: str, detail: dict[str, Any] | None = None) -> None:
    """Queue a flag onto an earlier trace when saved."""
    traced = _trace.get()
    if traced is not None and not traced.redacted and trace_id and trace_id != traced.id:
        payload = detail | {"by": traced.id} if detail else {"by": traced.id}
        traced.marks.append((trace_id, flag_name, traced.plain(payload)))


def searchable(text: str | None) -> None:
    traced = _trace.get()
    if traced is not None and not traced.redacted and text and text not in traced.text:
        traced.text.append(text)


def redact() -> None:
    """Switch the active trace to privacy-first metadata-only mode."""
    traced = _trace.get()
    if traced is not None:
        traced.enable_redaction()


def label(name: str) -> None:
    """Name the trace by what it turned out to be."""
    traced = _trace.get()
    if traced is not None:
        traced.root.name = name


def outsider(reason: str) -> None:
    """Record only rejection reason for an outsider request."""
    traced = _trace.get()
    if traced is not None:
        traced.outsider = reason


def drop() -> None:
    """Discard the active trace so nothing reaches storage."""
    traced = _trace.get()
    if traced is not None:
        traced.drop()


def current_id() -> str:
    traced = _trace.get()
    return traced.id if traced else ""


def watch(http: Any) -> None:
    """Attach HTTP step tracing hooks to an httpx Client."""
    http.event_hooks = {"request": [_http_sent], "response": [_http_step]}


def _http_sent(request_obj: Any) -> None:
    request_obj.extensions["falousi_sent"] = time.perf_counter()


def _http_step(response: Any) -> None:
    traced, parent = _trace.get(), _span.get()
    if traced is None or parent is None:
        return
    try:
        response.read()
        req_obj = response.request
        took = round(
            (time.perf_counter() - req_obj.extensions.get("falousi_sent", time.perf_counter()))
            * 1000
        )
        span = Span(
            f"{req_obj.method} {req_obj.url.host}{req_obj.url.path}",
            "http",
            {"status": response.status_code},
            traced.now_ms() - took,
        )
        span.ms = took
        sent_type = req_obj.headers.get("content-type", "")
        span.input = (
            body(sent_type, req_obj.content)
            if sent_type.startswith(TEXT_TYPES)
            else {"type": sent_type, "bytes": int(req_obj.headers.get("content-length") or 0)}
        )
        span.output = body(response.headers.get("content-type", ""), response.content)
        parent.children.append(span)
    except Exception as error:
        log.error("trace http step failed: %s", type(error).__name__)


def record_graph_node_span(name: str, input_data: Any, output_data: Any) -> None:
    """Record one LangGraph step span into the active trace."""
    with step(name, "graph_node", input=input_data) as sp:
        sp.output = output_data


__all__ = [
    "CASES",
    "CONTAINER",
    "DATA_URL",
    "FLAGS",
    "KEPT_HEADERS",
    "MAX_CORRECTIONS_CHARS",
    "MAX_TEXT",
    "MAX_WRITES",
    "PARTITION",
    "SCAN_LIMIT",
    "SECRET_SETTINGS",
    "SOURCES",
    "TABLE",
    "TEXT_TYPES",
    "TRACE_ID",
    "Media",
    "Sink",
    "Span",
    "Trace",
    "_http_sent",
    "_http_step",
    "_walk",
    "body",
    "connect",
    "cost",
    "current_id",
    "drop",
    "flag",
    "graph_topology",
    "headers",
    "label",
    "mark",
    "outsider",
    "percentile",
    "record_graph_node_span",
    "redact",
    "request",
    "searchable",
    "stats",
    "step",
    "watch",
    "write",
]
