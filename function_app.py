"""Azure Functions entry points. Every rule lives in falousi/; this file only wires requests to it."""

import hmac
import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache

import azure.functions as func
import httpx
import openai

from falousi import export, webapi
from falousi.core import Core, Settings
from falousi.dates import local_date
from falousi.net import quiet_http_logs
from falousi.parser import parse_text
from falousi.store import connect
from falousi.telegram import Telegram, handle_update
from falousi.transcribe import transcribe

quiet_http_logs()
log = logging.getLogger(__name__)
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


@dataclass(frozen=True)
class Deps:
    core: Core
    telegram: Telegram
    listen: object
    chat_id: int
    webhook_secret: str
    web: webapi.WebApi


def build(http):
    base_url, api_key = os.environ["FOUNDRY_BASE_URL"], os.environ["FOUNDRY_API_KEY"]
    foundry = openai.OpenAI(base_url=base_url, api_key=api_key, max_retries=1, http_client=http)
    deployment = os.environ["PARSE_DEPLOYMENT"]

    def parse(text, **labels):
        return parse_text(foundry, deployment, text, **labels)

    store = connect()
    if os.environ.get("TABLES_CONNECTION"):
        store.create_tables()
    core = Core(store, parse, Settings.from_env())

    def listen(audio, content_type="audio/ogg"):
        return transcribe(http, base_url, api_key, audio, content_type)

    return Deps(
        core=core,
        telegram=Telegram(os.environ["TELEGRAM_BOT_TOKEN"], http),
        listen=listen,
        web=webapi.WebApi(core, os.environ.get("WEB_SESSION_SECRET", ""), os.environ.get("WEB_BASE_URL", ""), listen),
        chat_id=int(os.environ["ALLOWED_CHAT_ID"]),
        webhook_secret=os.environ["TELEGRAM_WEBHOOK_SECRET"],
    )


@cache
def deps():
    return build(httpx.Client())


def secret_matches(given, expected):
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


@app.route(route="api/telegram", methods=["POST"])
def telegram_webhook(req: func.HttpRequest) -> func.HttpResponse:
    """Always an empty 200: an outsider learns nothing, and Telegram doesn't retry after an internal error."""
    try:
        d = deps()
        if secret_matches(req.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), d.webhook_secret):
            handle_update(json.loads(req.get_body()), d.core, d.telegram, d.listen, d.chat_id, datetime.now(UTC))
    except Exception as error:  # noqa: BLE001
        log.error("webhook failed: %s", type(error).__name__)
    return func.HttpResponse(status_code=200)


@app.route(route="api/health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse("ok")


@app.route(route="{*path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def web(req: func.HttpRequest) -> func.HttpResponse:
    """The web app and its API. Errors are logged by class only and answer with an empty 500."""
    try:
        path = req.route_params.get("path") or ""
        headers = {name.lower(): value for name, value in req.headers.items()}
        answer = deps().web.handle(req.method, path, dict(req.params), headers, req.get_body(), datetime.now(UTC))
    except Exception as error:  # noqa: BLE001
        log.error("web request failed: %s", type(error).__name__)
        return func.HttpResponse(status_code=500)
    return func.HttpResponse(
        answer.body, status_code=answer.status, headers=answer.headers, mimetype=answer.content_type or None
    )


@app.timer_trigger(schedule="0 0 6 * * 5", arg_name="timer")
def weekly_backup(timer: func.TimerRequest) -> None:
    try:
        d = deps()
        filename = f"falousi-backup-{local_date(datetime.now(UTC))}.json"
        d.telegram.send_document(d.chat_id, filename, export.dump(d.core.store))
    except Exception as error:  # noqa: BLE001
        log.error("backup failed: %s", type(error).__name__)
