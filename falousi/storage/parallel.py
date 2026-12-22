"""Context-preserving bounded thread-pool fan-out for independent I/O reads."""

from __future__ import annotations

import contextvars
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

_MAX_WORKERS = 8
_POOL = ThreadPoolExecutor(max_workers=_MAX_WORKERS, thread_name_prefix="falousi-io")


def run_parallel(tasks: dict[str, Callable[[], Any]]) -> dict[str, Any]:
    """Run independent zero-arg callables in parallel, preserving active ContextVars.

    Executes inline when given 0 or 1 tasks to avoid thread overhead.
    Each submitted task receives its own `contextvars.copy_context()` copy so
    `_read_timing`, `active_scope`, and `trace` context variables stay intact
    without concurrent Context entry.
    """
    if len(tasks) <= 1:
        return {key: fn() for key, fn in tasks.items()}

    futures: dict[str, Future[Any]] = {}
    for key, fn in tasks.items():
        ctx = contextvars.copy_context()
        futures[key] = _POOL.submit(ctx.run, fn)

    results: dict[str, Any] = {}
    first_error: BaseException | None = None
    for key, future in futures.items():
        try:
            results[key] = future.result()
        except BaseException as exc:
            if first_error is None:
                first_error = exc
    if first_error is not None:
        raise first_error
    return results
