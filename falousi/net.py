"""Rules shared by every outbound HTTP call."""

import logging
import time

RETRY_SECONDS = 1


def quiet_http_logs():
    # httpx logs full URLs at INFO, and Telegram URLs contain the bot token.
    for name in ("httpx", "httpcore", "openai", "azure"):
        logging.getLogger(name).setLevel(logging.WARNING)


def with_retry(send):
    """One retry with backoff on 429/5xx, none otherwise. HTTP errors raise."""
    response = send()
    if response.status_code == 429 or response.status_code >= 500:
        time.sleep(RETRY_SECONDS)
        response = send()
    response.raise_for_status()
    return response
