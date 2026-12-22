"""Azure Functions entry points.

Every rule lives in falousi/; this file only wires requests to it.
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import cache
from typing import TYPE_CHECKING, Any

import azure.functions as func

from falousi.runtime.net import quiet_http_logs

if TYPE_CHECKING:
    from falousi.runtime.wiring import Deps

quiet_http_logs()
log = logging.getLogger(__name__)
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def build(http: Any) -> Deps:
    from falousi.runtime.wiring import build_deps

    return build_deps(http)


@cache
def deps() -> Deps:
    import httpx

    return build(httpx.Client())


def secret_matches(given: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def _resolve_job_runtime(d: Deps, uid: str) -> tuple[Any, Any, int | None]:
    if not uid or uid == "owner":
        return d.core, d.agent, d.chat_id
    for_user = getattr(d, "for_user", None)
    if not callable(for_user):
        return d.core, d.agent, None
    rt = for_user(uid)
    users = getattr(d, "users", None)
    prof = users.get(uid) if users is not None else None
    raw_tg = (prof or {}).get("telegram_chat_id") or ""
    dest = int(raw_tg) if str(raw_tg).lstrip("-").isdigit() else None
    return rt.core, rt.agent, dest


def _build_work_payload(
    d: Deps,
    job: dict[str, Any],
    income: list[str],
    spending: list[str] | tuple[str, ...] = (),
    enrich: list[str] | tuple[str, ...] = (),
    user_id: str = "owner",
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
    if job and user_id and user_id != "owner":
        job["user_id"] = user_id
    return job


def _make_trace_offloader(pending_work: dict[str, Any]) -> Callable[[dict[str, Any]], bool]:
    """Return a callback that merges an offloaded trace into `pending_work` if under 48 KB."""

    def enqueue_trace(payload: dict[str, Any]) -> bool:
        candidate = dict(pending_work) | {"save_trace": payload, "trace": payload["id"]}
        if "job" not in candidate:
            candidate["job"] = "save_trace"
        if len(json.dumps(candidate, ensure_ascii=False).encode("utf-8")) > 48_000:
            return False
        pending_work.update(candidate)
        return True

    return enqueue_trace


def queue_work(
    d: Deps,
    work: func.Out[str],
    job: dict[str, Any],
    income: list[str],
    spending: list[str] | tuple[str, ...] = (),
    enrich: list[str] | tuple[str, ...] = (),
    user_id: str = "owner",
) -> None:
    """One queue message per request covering questions, enrich jobs, and agent hooks."""
    payload = _build_work_payload(d, job, income, spending, enrich, user_id=user_id)
    if payload:
        from falousi import trace

        work.set(json.dumps(payload | {"trace": trace.current_id()}, ensure_ascii=False))


@app.route(route="api/telegram", methods=["POST"])
@app.queue_output(arg_name="work", queue_name="work", connection="AzureWebJobsStorage")
def telegram_webhook(req: func.HttpRequest, work: func.Out[str]) -> func.HttpResponse:
    """Always empty 200 so outsiders learn nothing and Telegram skips retries."""
    try:
        from falousi import trace
        from falousi.domain import messages
        from falousi.telegram import handle_update

        d = deps()
        pending_work: dict[str, Any] = {}
        enqueue_trace = _make_trace_offloader(pending_work)
        try:
            with trace.request(d.traces, "telegram", "message", offload=enqueue_trace) as traced:
                if not secret_matches(
                    req.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), d.webhook_secret
                ):
                    trace.outsider("bad_secret")
                    return func.HttpResponse(status_code=200)

                resolved_uid = "owner"

                def on_user(user: dict[str, Any]) -> None:
                    nonlocal resolved_uid
                    resolved_uid = str(user.get("id") or "owner")

                def on_ask(question: str) -> str:
                    pending_work["question"] = question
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
                        users=getattr(d, "users", None),
                        resolve_user=getattr(d, "for_user", None),
                        on_user_resolved=on_user,
                    )
                _build_work_payload(d, pending_work, income, spending, enrich, user_id=resolved_uid)
                if pending_work:
                    pending_work["trace"] = traced.id
        finally:
            if pending_work:
                work.set(json.dumps(pending_work, ensure_ascii=False))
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
    uid = str(work.get("user_id") or "owner")
    u_core, u_agent, dest_chat_id = _resolve_job_runtime(d, uid)
    redact_job = uid != "owner"

    enrich_rows: list[str] = []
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
                if redact_job:
                    trace.redact()
                traced.root.output = u_core.enrich_entry(row_key, datetime.now(UTC))
        except Exception as error:
            log.error("queued enrich failed: %s", type(error).__name__)
    question = work.get("question")
    if question and u_agent:
        try:
            with trace.request(
                d.traces, "job", "question", input=question, parent=work.get("trace", "")
            ) as traced:
                if redact_job:
                    trace.redact()
                trace.searchable(question)
                turn = u_agent.chat_turn(question, datetime.now(UTC), source="telegram")
                traced.root.output = turn["text"]
                if dest_chat_id is not None:
                    buttons = (
                        {"reply_markup": undo_button(turn["run_id"])} if turn["changes"] else {}
                    )
                    d.telegram.call(
                        "sendMessage", chat_id=dest_chat_id, text=turn["text"], **buttons
                    )
        except Exception as error:
            log.error("queued question failed: %s", type(error).__name__)
    if work.get("entries") and u_agent:
        try:
            with trace.request(
                d.traces, "job", "entry check", input=work["entries"], parent=work.get("trace", "")
            ) as traced:
                if redact_job:
                    trace.redact()
                traced.root.output = u_agent.check_entries(work["entries"], datetime.now(UTC))
        except Exception as error:
            log.error("queued entry check failed: %s", type(error).__name__)
    for income in work.get("income", []) if u_agent else ():
        assert u_agent is not None
        try:
            with trace.request(
                d.traces, "job", "income", input=income, parent=work.get("trace", "")
            ) as traced:
                if redact_job:
                    trace.redact()
                traced.root.output = u_agent.split_income(income, datetime.now(UTC))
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
        users = getattr(d, "users", None)
        for_user = getattr(d, "for_user", None)
        if users is not None and callable(for_user):
            for user in users.list_users():
                if user["id"] == "owner" or user.get("status") != "active":
                    continue
                rt = for_user(user["id"])
                if rt.agent is not None:
                    with trace.request(d.traces, "job", "agent tick") as traced:
                        trace.redact()
                        traced.root.output = rt.agent.tick(datetime.now(UTC))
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
        path = req.route_params.get("path") or ""
        clean_path = path.strip("/")
        headers = {name.lower(): value for name, value in req.headers.items()}
        if req.method == "GET":
            from falousi.api.static_files import SECURITY_HEADERS, is_static_path, serve_static

            if is_static_path(clean_path):
                started = time.perf_counter_ns()
                answer = serve_static("/" + clean_path, headers)
                total_ms = (time.perf_counter_ns() - started) / 1_000_000
                resp_headers = (
                    SECURITY_HEADERS
                    | answer.headers
                    | {"Server-Timing": f"total;dur={total_ms:.2f}"}
                )
                return func.HttpResponse(
                    answer.body,
                    status_code=answer.status,
                    headers=resp_headers,
                    mimetype=answer.content_type or None,
                )

        from falousi import trace

        d = deps()
        body = req.get_body()
        if clean_path == "api/inbound/sms":
            trace_source = "sms"
        elif clean_path in ("api/inbound/thndr", "api/inbound/email"):
            trace_source = "email"
        else:
            trace_source = "web"
        sent: dict[str, Any] = {
            "query": dict(req.params),
            "headers": trace.headers(headers),
            "body": {"bytes": len(body)},
        }
        pending_work: dict[str, Any] = {}
        trace_timing: dict[str, Any] = {}
        enqueue_trace = _make_trace_offloader(pending_work)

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
            if answer.status in (401, 403):
                trace.outsider(f"http {answer.status}")
            elif not traced.redacted:
                if clean_path not in ("login", "api/restore", "api/inbound/sms"):
                    sent["body"] = trace.body(headers.get("content-type"), body)
                if (
                    req.method == "GET"
                    and answer.status in (200, 304)
                    and not traced.worth_saving()
                ):
                    traced.root.output = {"status": answer.status, "bytes": len(answer.body)}
                else:
                    if answer.headers.get("Content-Encoding") == "gzip":
                        traced.root.output = {
                            "status": answer.status,
                            "body": {"bytes": len(answer.body), "encoding": "gzip"},
                        }
                    else:
                        shown = trace.body(answer.content_type, answer.body)
                        traced.root.output = {"status": answer.status, "body": shown}
                        if isinstance(shown, dict):
                            trace.searchable(shown.get("reply"))
            else:
                traced.root.output = {"status": answer.status}
            req_uid = getattr(d.web, "last_authenticated_user_id", "owner")
            _build_work_payload(d, pending_work, income, spending, enrich, user_id=req_uid)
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


def __getattr__(name: str) -> Any:
    if name == "Deps":
        from falousi.runtime.wiring import Deps

        return Deps
    raise AttributeError(f"module 'function_app' has no attribute {name!r}")
