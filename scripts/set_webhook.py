"""Point Telegram at the deployed app. Usage: python scripts/set_webhook.py https://<host>"""

import os
import sys

from common import load_settings, run

from falousi.telegram import Telegram


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    load_settings("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET")
    telegram = Telegram()
    telegram.call(
        "setWebhook",
        url=f"{sys.argv[1].rstrip('/')}/api/telegram",
        secret_token=os.environ["TELEGRAM_WEBHOOK_SECRET"],
        max_connections=1,
        allowed_updates=[
            "message",
            "callback_query",
            "message_reaction",
        ],  # callback_query: Undo buttons; message_reaction: confirm prompts with emoji
        drop_pending_updates=True,
    )
    info = telegram.call("getWebhookInfo")
    print(f"url: {info['url']}")
    print(f"max_connections: {info.get('max_connections')}")
    print(f"pending: {info.get('pending_update_count')}")
    print(f"last error: {info.get('last_error_message', 'none')}")


if __name__ == "__main__":
    run(main)
