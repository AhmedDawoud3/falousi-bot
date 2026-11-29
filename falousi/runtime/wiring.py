"""Runtime dependency container and cold-start-deferred application builder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from falousi import api, trace
    from falousi.agent import Agent
    from falousi.core import Core
    from falousi.telegram import Telegram


@dataclass(frozen=True)
class Deps:
    """Initialized runtime dependencies shared across HTTP, webhook, timer, and queue triggers."""

    core: Core
    telegram: Telegram
    listen: object
    chat_id: int
    webhook_secret: str
    web: api.WebApi
    agent: Agent | None
    read_photo: object
    traces: trace.Sink
    read_sms: object


def build_deps(http: Any) -> Deps:
    """Wire Store, Trace Sink, Core, Agent, Telegram, and WebApi onto `http`."""
    from falousi import api, trace
    from falousi.agent import Agent
    from falousi.core import Core, Settings
    from falousi.llm.factory import FoundryConfig, build_lazy_client
    from falousi.runtime.model_steps import build_core_steps, build_reader_steps
    from falousi.storage import store as store_mod
    from falousi.telegram import Telegram

    trace.watch(http)
    cfg = FoundryConfig.from_env()
    foundry, lazy_client = build_lazy_client(http, cfg.base_url, cfg.api_key)

    store = store_mod.connect()
    traces = trace.connect()
    if os.environ.get("TABLES_CONNECTION"):
        store.create_tables()
        traces.create()

    steps = build_core_steps(http, cfg, foundry, store)
    counted = steps["counted"]

    settings = Settings.from_env()
    chat_id = int(os.environ["ALLOWED_CHAT_ID"])
    telegram = Telegram(os.environ["TELEGRAM_BOT_TOKEN"], http)

    def send(text: str, reply_markup: Any = None) -> None:
        telegram.call(
            "sendMessage",
            chat_id=chat_id,
            text=text,
            **({"reply_markup": reply_markup} if reply_markup else {}),
        )

    def send_document(filename: str, data: bytes) -> None:
        telegram.send_document(chat_id, filename, data)

    core = Core(
        store,
        steps["parse"],
        settings,
        steps["guess"],
        seed=False,
        send_document=send_document,
        send_text=send,
        categorize=steps["categorize"],
        categorize_lines=steps["categorize_lines"],
        fit_category=steps["fit_category"],
        tidy_categories=steps["tidy_categories"],
        estimate_price=steps["estimate_price"],
        match_merchant_alias=steps["match_merchant_alias"],
        match_sms_candidate=steps["match_sms_candidate"],
        categorize_decision=steps["categorize_decision"],
        categorize_lines_v2=steps["categorize_lines_v2"],
        plan_category_command=steps["plan_category_command"],
    )

    readers = build_reader_steps(cfg, foundry, store, core, counted)

    agent = None
    if cfg.analysis_deployment:
        agent = Agent(
            core,
            lazy_client,
            cfg.analysis_deployment,
            send,
            max_steps=int(os.environ.get("AGENT_MAX_STEPS", "20")),
            every_n_entries=int(os.environ.get("AGENT_EVERY_N_ENTRIES", "20")),
            max_messages=int(os.environ.get("AGENT_MAX_MESSAGES_PER_DAY", "3")),
            reasoning_effort=os.environ.get("AGENT_REASONING_EFFORT", "medium"),
        )

    web_api = api.WebApi(
        core,
        os.environ.get("WEB_SESSION_SECRET", ""),
        os.environ.get("WEB_BASE_URL", ""),
        steps["listen"],
        agent,
        os.environ.get("INBOUND_EMAIL_SECRET", ""),
        readers["read_email"],
        readers["read_photo"],
        send,
        os.environ.get("WEB_PASSWORD_HASH", ""),
        translate=readers["translate"],
        traces=traces,
        read_sms=readers["read_sms"],
        read_mapping=readers["read_mapping"],
        suggest_budget=readers["suggest_budget"],
        inbound_sms_secret=os.environ.get("INBOUND_SMS_SECRET", ""),
    )
    return Deps(
        core=core,
        telegram=telegram,
        listen=steps["listen"],
        web=web_api,
        agent=agent,
        read_photo=readers["read_photo"],
        traces=traces,
        read_sms=readers["read_sms"],
        chat_id=chat_id,
        webhook_secret=os.environ["TELEGRAM_WEBHOOK_SECRET"],
    )
