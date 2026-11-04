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

from falousi import export, messages, readers, translate as tr_mod, usage, webapi
from falousi.agent import Agent, guess_unlogged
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
    agent: Agent | None
    read_photo: object


def build(http):
    base_url, api_key = os.environ["FOUNDRY_BASE_URL"], os.environ["FOUNDRY_API_KEY"]
    foundry = openai.OpenAI(base_url=base_url, api_key=api_key, max_retries=1, http_client=http)
    deployment = os.environ["PARSE_DEPLOYMENT"]
    analysis = os.environ.get("ANALYSIS_DEPLOYMENT", "")
    vision = os.environ.get("VISION_DEPLOYMENT", "")
    translator = os.environ.get("TRANSLATE_DEPLOYMENT") or deployment
    store = connect()
    if os.environ.get("TABLES_CONNECTION"):
        store.create_tables()

    def counted(name):
        return lambda spent: usage.record(store, datetime.now(UTC), name, spent)

    def parse(text, **labels):
        return parse_text(foundry, deployment, text, on_usage=counted(deployment), **labels)

    def listen(audio, content_type="audio/ogg"):
        return transcribe(http, base_url, api_key, audio, content_type)

    def guess(notes, gap):
        if not analysis or usage.over_cap(store, datetime.now(UTC)):
            return ""
        return guess_unlogged(foundry, analysis, notes, gap, counted(analysis))

    # Both readers stay off until Gate G1b measures them on real samples.
    read_photo = None
    if vision:

        def read_photo(image, media_type):
            return readers.read_screenshot(foundry, vision, image, media_type, counted(vision))

    read_email = None
    if analysis and os.environ.get("THNDR_READER_ENABLED") == "1":

        def read_email(subject, body):
            return readers.read_email(foundry, analysis, subject, body, counted(analysis))

    settings = Settings.from_env()
    chat_id = int(os.environ["ALLOWED_CHAT_ID"])
    telegram = Telegram(os.environ["TELEGRAM_BOT_TOKEN"], http)
    core = Core(store, parse, settings, guess)

    def send(text):
        telegram.call("sendMessage", chat_id=chat_id, text=text)

    agent = None
    if analysis:
        agent = Agent(
            core,
            foundry,
            analysis,
            send,
            max_steps=int(os.environ.get("AGENT_MAX_STEPS", "20")),
            every_n_entries=int(os.environ.get("AGENT_EVERY_N_ENTRIES", "20")),
            max_messages=int(os.environ.get("AGENT_MAX_MESSAGES_PER_DAY", "3")),
        )
    web_api = webapi.WebApi(
        core,
        os.environ.get("WEB_SESSION_SECRET", ""),
        os.environ.get("WEB_BASE_URL", ""),
        listen,
        agent,
        os.environ.get("INBOUND_EMAIL_SECRET", ""),
        read_email,
        read_photo,
        send,
        os.environ.get("WEB_PASSWORD_HASH", ""),
        translate=lambda texts, target: (
            tr_mod.translate_texts(None, "", texts, target, store=store)
            if usage.over_cap(store, datetime.now(UTC))
            else tr_mod.translate_texts(foundry, translator, texts, target, store=store, on_usage=counted(translator))
        ),
    )
    return Deps(
        core=core,
        telegram=telegram,
        listen=listen,
        web=web_api,
        agent=agent,
        read_photo=read_photo,
        chat_id=chat_id,
        webhook_secret=os.environ["TELEGRAM_WEBHOOK_SECRET"],
    )


@cache
def deps():
    return build(httpx.Client())


def secret_matches(given, expected):
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


@app.route(route="api/telegram", methods=["POST"])
@app.queue_output(arg_name="work", queue_name="work", connection="AzureWebJobsStorage")
def telegram_webhook(req: func.HttpRequest, work: func.Out[str]) -> func.HttpResponse:
    """Always an empty 200: an outsider learns nothing, and Telegram doesn't retry after an internal error."""
    try:
        d = deps()
        if secret_matches(req.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), d.webhook_secret):

            def on_ask(question):
                work.set(json.dumps({"question": question}, ensure_ascii=False))
                return messages.ASK_QUEUED

            handle_update(
                json.loads(req.get_body()),
                d.core,
                d.telegram,
                d.listen,
                d.chat_id,
                datetime.now(UTC),
                on_ask if d.agent else None,
                d.read_photo,
            )
    except Exception as error:  # noqa: BLE001
        log.error("webhook failed: %s", type(error).__name__)
    return func.HttpResponse(status_code=200)


@app.queue_trigger(arg_name="message", queue_name="work", connection="AzureWebJobsStorage")
def answer_question(message: func.QueueMessage) -> None:
    """Slow work runs here, so the webhook answers quickly."""
    try:
        d = deps()
        question = json.loads(message.get_body())["question"]
        d.telegram.call("sendMessage", chat_id=d.chat_id, text=d.agent.answer(question, datetime.now(UTC)))
    except Exception as error:  # noqa: BLE001
        log.error("question failed: %s", type(error).__name__)


@app.timer_trigger(schedule="0 0 * * * *", arg_name="timer")
def agent_tick(timer: func.TimerRequest) -> None:
    try:
        d = deps()
        if d.agent:
            d.agent.tick(datetime.now(UTC))
    except Exception as error:  # noqa: BLE001
        log.error("agent tick failed: %s", type(error).__name__)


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
