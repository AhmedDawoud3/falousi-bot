"""Rules shared by every outbound HTTP call."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

RETRY_SECONDS = 1


def quiet_http_logs() -> None:
    """Keep transport/SDK loggers at WARNING so tokens in URLs never leak."""
    for name in ("httpx", "httpcore", "openai", "azure"):
        logging.getLogger(name).setLevel(logging.WARNING)


def with_retry(send: Callable[[], Any]) -> Any:
    """One retry with backoff on 429/5xx, none otherwise. HTTP errors raise."""
    response = send()
    if response.status_code == 429 or response.status_code >= 500:
        time.sleep(RETRY_SECONDS)
        response = send()
    response.raise_for_status()
    return response
