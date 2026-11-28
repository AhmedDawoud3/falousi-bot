"""Azure Functions entry points.

Every rule lives in falousi/; this file only wires requests to it.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from typing import TYPE_CHECKING, Any

import azure.functions as func

from falousi.net import quiet_http_logs

if TYPE_CHECKING:
    from falousi import api, trace
    from falousi.agent import Agent
    from falousi.core import Core
    from falousi.telegram import Telegram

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
    web: api.WebApi
    agent: Agent | None
    read_photo: object
    traces: trace.Sink
    read_sms: object


def build(http: Any) -> Deps:
    from falousi import api, trace, usage
    from falousi.agent import Agent
    from falousi.core import Core, Settings
    from falousi.llm.factory import (
        FoundryConfig,
        build_lazy_client,
        count_usage,
        tracked_step,
    )
    from falousi.store import connect
    from falousi.telegram import Telegram

    trace.watch(http)
    cfg = FoundryConfig.from_env()
    base_url, api_key = cfg.base_url, cfg.api_key
    foundry, lazy_client = build_lazy_client(http, base_url, api_key)

    deployment = cfg.parse_deployment
    analysis = cfg.analysis_deployment
    vision = cfg.vision_deployment
    translator = cfg.translate_deployment
    store = connect()
    traces = trace.connect()
    if os.environ.get("TABLES_CONNECTION"):
        store.create_tables()
        traces.create()

    def counted(name: str) -> Any:
        return count_usage(store, name)

    model_step = tracked_step

    def parse(text: str, **labels: Any) -> Any:
        from falousi.capture.parser import parse_text

        trace.searchable(text)
        return model_step(
            "parse",
            deployment,
            {"text": text, **labels},
            lambda: parse_text(foundry(), deployment, text, on_usage=counted(deployment), **labels),
            is_unknown=lambda out: out.intent == "unknown",
        )

    def fit_category(label: str, tree: Any = (), note: str = "", merchant: str = "") -> Any:
        from falousi.capture.parser import fit_category as fit

        return model_step(
            "fit_category",
            deployment,
            {"label": label, "merchant": merchant},
            lambda: fit(
                foundry(),
                deployment,
                label,
                tree=tree,
                note=note,
                merchant=merchant,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: not out,
        )

    def tidy_categories(tree: Any = ()) -> Any:
        from falousi.capture.parser import tidy_categories as tidy

        return model_step(
            "tidy_categories",
            deployment,
            {"categories": len(tree)},
            lambda: tidy(foundry(), deployment, tree=tree, on_usage=counted(deployment)),
            is_unknown=lambda out: not out,
        )

    def categorize(
        note: str,
        examples: Any = (),
        merchant: str = "",
        kind: str = "free",
        amount: float | None = None,
        items: Any = (),
    ) -> Any:
        from falousi.capture.parser import categorize_entry

        trace.searchable(note)
        return model_step(
            "categorize",
            deployment,
            {"note": note, "merchant": merchant, "kind": kind},
            lambda: categorize_entry(
                foundry(),
                deployment,
                note,
                examples=examples,
                merchant=merchant,
                kind=kind,
                amount=amount,
                items=items,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: not out,
        )

    def categorize_lines(lines: Any, examples: Any = (), merchant: str = "") -> Any:
        from falousi.capture.parser import categorize_receipt_lines

        return model_step(
            "categorize_lines",
            deployment,
            {"count": len(lines), "merchant": merchant},
            lambda: categorize_receipt_lines(
                foundry(),
                deployment,
                lines,
                examples=examples,
                merchant=merchant,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: not out,
        )

    def estimate_price(item_name: str, city: str = "Cairo") -> Any:
        from falousi.capture.parser import estimate_unit_price

        return model_step(
            "estimate_price",
            deployment,
            {"item": item_name, "city": city},
            lambda: estimate_unit_price(
                foundry(),
                deployment,
                item_name,
                city=city,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: out is None,
        )

    def categorize_decision(payload: dict[str, Any]) -> Any:
        from falousi.categories import llm_decide_category

        entry = payload.get("entry") or {}
        trace.searchable(entry.get("note", ""))
        return model_step(
            "categorize_decide",
            deployment,
            {
                "note": entry.get("note", ""),
                "merchant": entry.get("merchant", ""),
                "allowed_root_id": payload.get("allowed_root_id", ""),
            },
            lambda: llm_decide_category(
                foundry(), deployment, payload, on_usage=counted(deployment)
            ),
            is_unknown=lambda out: not out or out.get("action") == "uncertain",
        )

    def plan_category_command(payload: dict[str, Any]) -> Any:
        from falousi.categories import llm_plan_category_command

        trace.searchable(payload.get("instruction", ""))
        return model_step(
            "plan_category_command",
            deployment,
            {"instruction": payload.get("instruction", "")},
            lambda: llm_plan_category_command(
                foundry(), deployment, payload, on_usage=counted(deployment)
            ),
            is_unknown=lambda out: not out,
        )

    def listen(audio: bytes, content_type: str = "audio/ogg") -> str:
        from falousi.capture.transcribe import transcribe

        with trace.step("speech_to_text", "model", input=trace.Media(audio, content_type)) as step:
            step.output = transcribe(http, base_url, api_key, audio, content_type)
            return step.output

    def guess(notes: list[str], gap: str) -> str:
        if not analysis or usage.over_cap(store, datetime.now(UTC)):
            return ""
        from falousi.agent import guess_unlogged

        return model_step(
            "guess_unlogged",
            analysis,
            {"notes": notes, "gap": gap},
            lambda: guess_unlogged(foundry(), analysis, notes, gap, counted(analysis)),
        )

    # Both readers stay off until Gate G1b measures them on real samples.
    def active_accounts() -> list[str]:
        return [
            f"{row['name']}: {row['type']}"
            for row in core.read_accounts()
            if not row.get("archived")
        ]

    read_photo = None
    if vision:

        def read_photo(image: bytes, media_type: str) -> Any:
            from falousi.capture import readers

            return model_step(
                "read_screenshot",
                vision,
                trace.Media(image, media_type),
                lambda: readers.read_screenshot(
                    foundry(),
                    vision,
                    image,
                    media_type,
                    counted(vision),
                    core.category_tree(),
                    core.examples(""),
                    active_accounts(),
                ),
                is_unknown=lambda out: out.doc_type == "unknown",
            )

    def read_sms(text: str) -> Any:
        from falousi.capture import readers

        accounts = active_accounts()
        categories = core.category_tree()
        examples = core.examples(text)
        return model_step(
            "read_sms",
            deployment,
            {"text": text, "accounts": accounts, "examples": examples},
            lambda: readers.read_sms(
                foundry(), deployment, text, accounts, counted(deployment), categories, examples
            ),
            is_unknown=lambda out: out.kind == "unknown",
        )

    def read_mapping(columns: list[str], rows: list[list[str]]) -> Any:
        from falousi.capture import readers

        return model_step(
            "read_mapping",
            deployment,
            {"columns": columns, "rows": rows},
            lambda: readers.read_mapping(foundry(), deployment, columns, rows, counted(deployment)),
        )

    read_email = None
    if analysis and os.environ.get("THNDR_READER_ENABLED") == "1":

        def read_email(subject: str, body: str) -> Any:
            from falousi.capture import readers

            trace.searchable(subject)
            return model_step(
                "read_email",
                analysis,
                {"subject": subject, "body": body},
                lambda: readers.read_email(foundry(), analysis, subject, body, counted(analysis)),
            )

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

    def _capped_match_step(step_name: str, fn: Any, meta: dict[str, Any], *args: Any) -> Any:
        if usage.over_cap(store, datetime.now(UTC)):
            return None
        return model_step(
            step_name,
            deployment,
            meta,
            lambda: fn(foundry(), deployment, *args, on_usage=counted(deployment)),
        )

    def match_merchant_alias(spoken: str, known: list[dict[str, Any]]) -> Any:
        from falousi.capture import parser as parser_mod

        trace.searchable(spoken)
        return _capped_match_step(
            "match_merchant_alias",
            parser_mod.match_merchant_alias,
            {"spoken": spoken, "candidates": len(known)},
            spoken,
            known,
        )

    def match_sms_candidate(incoming: dict[str, Any], candidates: list[dict[str, Any]]) -> Any:
        from falousi.capture import parser as parser_mod

        return _capped_match_step(
            "match_sms_candidate",
            parser_mod.match_sms_candidate,
            {"incoming": incoming, "candidates": len(candidates)},
            incoming,
            candidates,
        )

    core = Core(
        store,
        parse,
        settings,
        guess,
        seed=False,
        send_document=send_document,
        send_text=send,
        categorize=categorize,
        categorize_lines=categorize_lines,
        fit_category=fit_category,
        tidy_categories=tidy_categories,
        estimate_price=estimate_price,
        match_merchant_alias=match_merchant_alias,
        match_sms_candidate=match_sms_candidate,
        categorize_decision=categorize_decision,
        plan_category_command=plan_category_command,
    )

    agent = None
    if analysis:
        agent = Agent(
            core,
            lazy_client,
            analysis,
            send,
            max_steps=int(os.environ.get("AGENT_MAX_STEPS", "20")),
            every_n_entries=int(os.environ.get("AGENT_EVERY_N_ENTRIES", "20")),
            max_messages=int(os.environ.get("AGENT_MAX_MESSAGES_PER_DAY", "3")),
            reasoning_effort=os.environ.get("AGENT_REASONING_EFFORT", "medium"),
        )

    def translate(texts: list[str], target: str) -> dict[str, str]:
        from falousi import translate as tr_mod

        with trace.step(
            "translate", "model", input={"texts": texts, "target": target}, deployment=translator
        ) as step:
            if usage.over_cap(store, datetime.now(UTC)):
                step.output = tr_mod.translate_texts(None, "", texts, target, store=store)
            else:
                step.output = tr_mod.translate_texts(
                    foundry(), translator, texts, target, store=store, on_usage=counted(translator)
                )
            return step.output

    def suggest_budget(ctx: dict[str, Any], *, lang: str = "ar") -> Any:
        from falousi.capture import parser as parser_mod

        budget_model = analysis or deployment
        trace.searchable(ctx.get("note", ""))
        return model_step(
            "suggest_budget",
            budget_model,
            {"income_pt": ctx["income_pt"], "mode": ctx["mode"], "note": ctx.get("note", "")},
            lambda: parser_mod.suggest_budget_split(
                foundry(),
                budget_model,
                ctx,
                lang=lang,
                on_usage=counted(budget_model),
            ),
        )

    web_api = api.WebApi(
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
        translate=translate,
        traces=traces,
        read_sms=read_sms,
        read_mapping=read_mapping,
        suggest_budget=suggest_budget,
        inbound_sms_secret=os.environ.get("INBOUND_SMS_SECRET", ""),
    )
    return Deps(
        core=core,
        telegram=telegram,
        listen=listen,
        web=web_api,
        agent=agent,
        read_photo=read_photo,
        traces=traces,
        read_sms=read_sms,
        chat_id=chat_id,
        webhook_secret=os.environ["TELEGRAM_WEBHOOK_SECRET"],
    )


@cache
def deps() -> Deps:
    import httpx

    return build(httpx.Client())


def secret_matches(given: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def _build_work_payload(
    d: Deps,
    job: dict[str, Any],
    income: list[str],
    spending: list[str] | tuple[str, ...] = (),
    enrich: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Combine queued jobs for a request into one JSON payload dict."""
    if income and d.agent:
        job["income"] = income
    if spending and d.agent:
        job["entries"] = list(spending)
    if enrich:
        keys = list(enrich)
        if len(keys) == 1:
            job["job"] = "enrich"
            job["row"] = keys[0]
        else:
            job["enrich"] = keys
    return job


def queue_work(
    d: Deps,
    work: func.Out[str],
    job: dict[str, Any],
    income: list[str],
    spending: list[str] | tuple[str, ...] = (),
    enrich: list[str] | tuple[str, ...] = (),
) -> None:
    """One queue message per request covering questions, enrich jobs, and agent hooks."""
    payload = _build_work_payload(d, job, income, spending, enrich)
    if payload:
        from falousi import trace

        work.set(json.dumps(payload | {"trace": trace.current_id()}, ensure_ascii=False))


@app.route(route="api/telegram", methods=["POST"])
@app.queue_output(arg_name="work", queue_name="work", connection="AzureWebJobsStorage")
def telegram_webhook(req: func.HttpRequest, work: func.Out[str]) -> func.HttpResponse:
    """Always empty 200 so outsiders learn nothing and Telegram skips retries."""
    try:
        from falousi import messages, trace
        from falousi.telegram import handle_update

        d = deps()
        with trace.request(d.traces, "telegram", "message") as traced:
            if not secret_matches(
                req.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), d.webhook_secret
            ):
                trace.outsider("bad_secret")
                return func.HttpResponse(status_code=200)

            job = {}

            def on_ask(question: str) -> str:
                job["question"] = question
                return messages.ASK_QUEUED

            traced.root.input = update = json.loads(req.get_body())
            with (
                d.core.collecting_income() as income,
                d.core.collecting_spending() as spending,
                d.core.collecting_enrich() as enrich,
            ):
                handle_update(
                    update,
                    d.core,
                    d.telegram,
                    d.listen,
                    d.chat_id,
                    datetime.now(UTC),
                    on_ask if d.agent else None,
                    d.read_photo,
                    d.read_sms,
                    d.agent.on_button if d.agent else None,
                )
            queue_work(d, work, job, income, spending, enrich)
    except Exception as error:
        log.error("webhook failed: %s", type(error).__name__)
    return func.HttpResponse(status_code=200)


@app.queue_trigger(arg_name="message", queue_name="work", connection="AzureWebJobsStorage")
def answer_question(message: func.QueueMessage) -> None:
    """Run slow work here so webhook answers fast; question and income fail independently."""
    try:
        from falousi import trace
        from falousi.telegram import undo_button

        d = deps()
        work = json.loads(message.get_body())
    except Exception as error:
        log.error("queued work failed: %s", type(error).__name__)
        return
    enrich_rows = []
    if work.get("job") == "enrich" and work.get("row"):
        enrich_rows.append(work["row"])
    for key in work.get("enrich", ()):
        if key not in enrich_rows:
            enrich_rows.append(key)
    for row_key in enrich_rows:
        try:
            with trace.request(
                d.traces, "job", "enrich", input=row_key, parent=work.get("trace", "")
            ) as traced:
                traced.root.output = d.core.enrich_entry(row_key, datetime.now(UTC))
        except Exception as error:
            log.error("queued enrich failed: %s", type(error).__name__)
    question = work.get("question")
    if question and d.agent:
        try:
            with trace.request(
                d.traces, "job", "question", input=question, parent=work.get("trace", "")
            ) as traced:
                trace.searchable(question)
                turn = d.agent.chat_turn(question, datetime.now(UTC), source="telegram")
                traced.root.output = turn["text"]
                buttons = {"reply_markup": undo_button(turn["run_id"])} if turn["changes"] else {}
                d.telegram.call("sendMessage", chat_id=d.chat_id, text=turn["text"], **buttons)
        except Exception as error:
            log.error("queued question failed: %s", type(error).__name__)
    if work.get("entries") and d.agent:
        try:
            with trace.request(
                d.traces, "job", "entry check", input=work["entries"], parent=work.get("trace", "")
            ) as traced:
                traced.root.output = d.agent.check_entries(work["entries"], datetime.now(UTC))
        except Exception as error:
            log.error("queued entry check failed: %s", type(error).__name__)
    for income in work.get("income", []) if d.agent else ():
        assert d.agent is not None
        try:
            with trace.request(
                d.traces, "job", "income", input=income, parent=work.get("trace", "")
            ) as traced:
                traced.root.output = d.agent.split_income(income, datetime.now(UTC))
        except Exception as error:
            log.error("queued income failed: %s", type(error).__name__)
    save_trace = work.get("save_trace") or (work if work.get("job") == "save_trace" else None)
    if save_trace:
        try:
            d.traces.write_offloaded(save_trace)
        except Exception as error:
            log.error("queued trace save failed: %s", type(error).__name__)


@app.timer_trigger(schedule="0 0 * * * *", arg_name="timer")
def agent_tick(timer: func.TimerRequest) -> None:
    try:
        from falousi import trace

        d = deps()
        if d.agent:
            with trace.request(d.traces, "job", "agent tick") as traced:
                traced.root.output = d.agent.tick(datetime.now(UTC))
    except Exception as error:
        log.error("agent tick failed: %s", type(error).__name__)


@app.route(route="api/health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse("ok")


@app.route(route="{*path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.queue_output(arg_name="work", queue_name="work", connection="AzureWebJobsStorage")
def web(req: func.HttpRequest, work: func.Out[str]) -> func.HttpResponse:
    """The web app and its API. Errors are logged by class only and answer with an empty 500."""
    try:
        from falousi import trace

        d = deps()
        path = req.route_params.get("path") or ""
        headers = {name.lower(): value for name, value in req.headers.items()}
        body = req.get_body()
        # Login form carries the password and restore carries backup rows: never keep bodies.
        clean_path = path.strip("/")
        trace_source = "sms" if clean_path == "api/inbound/sms" else "web"
        kept = (
            {"bytes": len(body)}
            if clean_path in ("login", "api/restore", "api/inbound/sms")
            else trace.body(headers.get("content-type"), body)
        )
        sent = {"query": dict(req.params), "headers": trace.headers(headers), "body": kept}
        pending_work = {}
        trace_timing = {}

        def enqueue_trace(payload: dict[str, Any]) -> bool:
            candidate = dict(pending_work) | {"save_trace": payload, "trace": payload["id"]}
            if "job" not in candidate:
                candidate["job"] = "save_trace"
            if len(json.dumps(candidate, ensure_ascii=False).encode("utf-8")) > 48_000:
                return False
            pending_work.update(candidate)
            return True

        with (
            trace.request(
                d.traces,
                trace_source,
                f"{req.method} /{path}",
                input=sent,
                offload=enqueue_trace,
                timing=trace_timing,
            ) as traced,
            d.core.collecting_income() as income,
            d.core.collecting_spending() as spending,
            d.core.collecting_enrich() as enrich,
        ):
            answer = d.web.handle(
                req.method, path, dict(req.params), headers, body, datetime.now(UTC)
            )
            shown = trace.body(answer.content_type, answer.body)
            traced.root.output = {"status": answer.status, "body": shown}
            if isinstance(shown, dict):
                trace.searchable(shown.get("reply"))
            if answer.status in (401, 403):
                trace.outsider(f"http {answer.status}")
            _build_work_payload(d, pending_work, income, spending, enrich)
            if pending_work:
                pending_work["trace"] = traced.id
        if pending_work:
            work.set(json.dumps(pending_work, ensure_ascii=False))
    except Exception as error:
        log.error("web request failed: %s", type(error).__name__)
        return func.HttpResponse(status_code=500)
    resp_headers = dict(answer.headers)
    if "ms" in trace_timing and "Server-Timing" in resp_headers:
        desc = 'trace;desc="queued"' if trace_timing.get("queued") else "trace"
        resp_headers["Server-Timing"] = (
            f"{resp_headers['Server-Timing']}, {desc};dur={trace_timing['ms']:.2f}"
        )
    return func.HttpResponse(
        answer.body,
        status_code=answer.status,
        headers=resp_headers,
        mimetype=answer.content_type or None,
    )


@app.timer_trigger(schedule="0 0 6 * * 5", arg_name="timer")
def weekly_backup(timer: func.TimerRequest) -> None:
    try:
        from falousi import trace

        d = deps()
        with trace.request(d.traces, "job", "backup") as traced:
            result = d.core.send_backup(datetime.now(UTC))
            traced.root.output = {
                "file": result.get("file", ""),
                "bytes": result.get("bytes", 0),
                "ok": result.get("ok", False),
            }
    except Exception as error:
        log.error("backup failed: %s", type(error).__name__)
