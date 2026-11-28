"""Request traces for the owner: one tree of steps per request with secret scrubbing."""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import math
import os
import re
import time
from collections import defaultdict
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi import dates

log = logging.getLogger(__name__)
TABLE = CONTAINER = "traces"
CASES = "evalcases"
PARTITION = "x"
SECRET_SETTINGS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "FOUNDRY_API_KEY",
    "WEB_SESSION_SECRET",
    "WEB_PASSWORD_HASH",
    "INBOUND_EMAIL_SECRET",
    "INBOUND_SMS_SECRET",
    "TABLES_CONNECTION",
    "APPLICATIONINSIGHTS_CONNECTION_STRING",
)
KEPT_HEADERS = {
    "content-type",
    "content-length",
    "x-message-id",
    "x-seconds",
    "x-lang",
    "origin",
    "user-agent",
}
TEXT_TYPES = ("application/json", "text/", "application/x-www-form-urlencoded")
DATA_URL = re.compile(r"(data:[\w/+.-]+;base64,)[A-Za-z0-9+/=]+")
MAX_TEXT = 4000
MAX_WRITES = 200
MAX_CORRECTIONS_CHARS = 30_000
SCAN_LIMIT = 5000
FLAGS = ("bad", "corrected", "failed", "unknown", "eval")
SOURCES = ("telegram", "web", "email", "job", "sms")
TRACE_ID = re.compile(r"\d{13}-[0-9a-f]{8}")


class Media:
    """Bytes worth keeping as a file: audio or screenshot."""

    def __init__(self, data: bytes | bytearray, content_type: str | None) -> None:
        self.data = bytes(data)
        self.content_type = content_type or "application/octet-stream"


class Span:
    """Single step node in a request trace tree."""

    def __init__(self, name: str, kind: str, fields: dict[str, Any], start: int) -> None:
        self.name = name
        self.kind = kind
        self.fields: dict[str, Any] = dict(fields)
        self.input: Any = None
        self.output: Any = None
        self.error: str | None = None
        self.children: list[Span] = []
        self.start = start
        self.ms: int | None = None


class Trace:
    """In-memory request trace accumulator."""

    def __init__(self, source: str, name: str, parent: str) -> None:
        from falousi.store import time_key

        now = datetime.now(UTC)
        self.id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        self.source, self.parent, self.created = source, parent, now
        self.started = time.perf_counter()
        self.root = Span(name, "request", {}, 0)
        self.media: list[Media] = []
        self.text: list[str] = []
        self.writes: list[str] = []
        self.models: set[str] = set()
        self.usd = 0.0
        self.outsider = ""
        self.flags: set[str] = set()
        self.marks: list[tuple[str, str, dict[str, Any]]] = []
        self.dropped = False
        self.secrets = [os.environ[n] for n in SECRET_SETTINGS if len(os.environ.get(n, "")) >= 8]

    def now_ms(self) -> int:
        return round((time.perf_counter() - self.started) * 1000)

    def scrub(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, "[secret]")
        return DATA_URL.sub(r"\1[kept as step media]", text)

    def plain(self, value: Any) -> Any:
        """JSON-ready copy with secrets scrubbed."""
        if isinstance(value, Media):
            self.media.append(value)
            return {
                "media": len(self.media) - 1,
                "type": value.content_type,
                "bytes": len(value.data),
            }
        if isinstance(value, str):
            return self.scrub(value)
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if isinstance(value, dict):
            return {self.scrub(str(key)): self.plain(item) for key, item in value.items()}
        if isinstance(value, list | tuple | set):
            return [self.plain(item) for item in value]
        if value is None or isinstance(value, bool | int | float):
            return value
        return self.scrub(str(value))

    def _span_doc(self, span: Span) -> dict[str, Any]:
        return {
            "name": self.scrub(span.name),
            "kind": span.kind,
            "start_ms": span.start,
            "ms": span.ms,
            "error": span.error,
            "fields": self.plain(span.fields),
            "input": self.plain(span.input),
            "output": self.plain(span.output),
            "children": [self._span_doc(child) for child in span.children],
        }

    def spans(self, span: Span | None = None) -> Generator[Span]:
        node = span or self.root
        yield node
        for child in node.children:
            yield from self.spans(child)

    def drop(self) -> None:
        self.dropped = True

    def worth_saving(self) -> bool:
        if self.dropped:
            return False
        return bool(self.outsider or self.marks) or any(
            span.kind in ("http", "write") or span.error for span in self.spans()
        )

    def step_stats(self) -> dict[str, list[Any]]:
        stats: dict[str, tuple[int, float]] = {}
        for span in self.spans():
            if span.kind in ("model", "agent", "tool", "graph"):
                name = "tools" if span.kind == "tool" else span.name.split(" ")[0]
                ms, usd = stats.get(name, (0, 0.0))
                stats[name] = (ms + (span.ms or 0), usd + span.fields.get("usd", 0))
        return {name: [ms, round(usd, 6)] for name, (ms, usd) in stats.items()}

    def document(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "parent": self.parent,
            "created_utc": self.created.isoformat(),
            "root": self._span_doc(self.root),
        }

    def index(self) -> dict[str, Any]:
        errors = sorted({span.error for span in self.spans() if span.error})
        row: dict[str, Any] = {
            "PartitionKey": PARTITION,
            "RowKey": self.id,
            "source": self.source,
            "name": self.scrub(self.root.name),
            "status": "outsider" if self.outsider else "error" if errors else "ok",
            "created_utc": self.created.isoformat(),
            "ms": self.root.ms or 0,
        }
        if self.outsider:
            return row | {"reason": self.outsider}
        flags = self.flags | ({"failed"} if errors else set())
        return row | {
            "flags": ",".join(sorted(flags)),
            "flagged": bool(flags),
            "parent": self.parent,
            "errors": ",".join(errors),
            "usd": self.usd,
            "models": ",".join(sorted(self.models)),
            "steps": sum(1 for _ in self.spans()) - 1,
            "media": len(self.media),
            "text": self.scrub("\n".join(self.text))[:MAX_TEXT],
            "writes": json.dumps(self.writes[:MAX_WRITES], ensure_ascii=False),
            "stepstats": json.dumps(self.step_stats()),
        }


_trace: ContextVar[Trace | None] = ContextVar("trace", default=None)
_span: ContextVar[Span | None] = ContextVar("span", default=None)


class Sink:
    """Persist trace index rows, full JSON trees, media blobs, and eval cases."""

    SLOW_SAVE_MS = 100.0
    OFFLOAD_MAX_BYTES = 48_000

    def __init__(self, table: Any, container: Any, cases: Any) -> None:
        self.table, self.container, self.cases = table, container, cases
        self.last_save_ms = 0.0

    def create(self) -> None:
        from azure.core.exceptions import ResourceExistsError

        for creator in (
            self.table.create_table,
            self.container.create_container,
            self.cases.create_table,
        ):
            with contextlib.suppress(ResourceExistsError):
                creator()

    def prepare(self, traced: Trace) -> dict[str, Any]:
        document = b""
        media: list[tuple[int, bytes, str]] = []
        if not traced.outsider:
            document = json.dumps(traced.document(), ensure_ascii=False).encode("utf-8")
            media = [
                (number, item.data, item.content_type) for number, item in enumerate(traced.media)
            ]
        return {
            "id": traced.id,
            "outsider": bool(traced.outsider),
            "index": traced.index(),
            "document": document,
            "media": media,
            "marks": list(traced.marks),
        }

    def offload_payload(self, prepared: dict[str, Any]) -> dict[str, Any] | None:
        payload = {
            "id": prepared["id"],
            "outsider": prepared["outsider"],
            "index": prepared["index"],
            "document": prepared["document"].decode("utf-8") if prepared["document"] else "",
            "media": [
                {
                    "number": number,
                    "data": base64.b64encode(data).decode("ascii"),
                    "content_type": content_type,
                }
                for number, data, content_type in prepared["media"]
            ],
            "marks": prepared["marks"],
        }
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > self.OFFLOAD_MAX_BYTES:
            return None
        return payload

    def write_prepared(self, prepared: dict[str, Any]) -> float:
        from azure.storage.blob import ContentSettings

        started = time.perf_counter_ns()
        if not prepared["outsider"]:
            for number, data, content_type in prepared["media"]:
                self.container.upload_blob(
                    f"{prepared['id']}/{number}",
                    data,
                    overwrite=True,
                    content_settings=ContentSettings(content_type=content_type),
                )
            self.container.upload_blob(
                f"{prepared['id']}/trace.json",
                prepared["document"],
                overwrite=True,
                content_settings=ContentSettings(content_type="application/json"),
            )
        self.table.upsert_entity(prepared["index"])
        for trace_id, flag_name, detail in prepared["marks"]:
            try:
                self.mark(trace_id, flag_name, detail)
            except Exception as error:
                log.error("trace mark failed: %s", type(error).__name__)
        elapsed_ms = round((time.perf_counter_ns() - started) / 1_000_000, 2)
        self.last_save_ms = elapsed_ms
        return elapsed_ms

    def write_offloaded(self, payload: dict[str, Any]) -> float:
        doc = payload.get("document")
        if isinstance(doc, dict):
            doc_bytes = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        elif isinstance(doc, str) and doc:
            doc_bytes = doc.encode("utf-8")
        else:
            doc_bytes = b""
        return self.write_prepared(
            {
                "id": payload["id"],
                "outsider": bool(payload.get("outsider")),
                "index": payload["index"],
                "document": doc_bytes,
                "media": [
                    (item["number"], base64.b64decode(item["data"]), item["content_type"])
                    for item in payload.get("media", ())
                ],
                "marks": payload.get("marks", []),
            }
        )

    def save(self, traced: Trace) -> float:
        return self.write_prepared(self.prepare(traced))

    def mark(
        self,
        trace_id: str,
        flag_name: str,
        detail: dict[str, Any] | None = None,
        note: str | None = None,
    ) -> None:
        row = self.table.get_entity(PARTITION, trace_id)
        flags = {name for name in row.get("flags", "").split(",") if name} | {flag_name}
        fields: dict[str, Any] = {
            "PartitionKey": PARTITION,
            "RowKey": trace_id,
            "flags": ",".join(sorted(flags)),
            "flagged": True,
        }
        if note is not None:
            fields["note"] = note
        if detail is not None:
            corrections = [*json.loads(row.get("corrections") or "[]"), detail]
            while (
                len(corrections) > 1
                and len(json.dumps(corrections, ensure_ascii=False)) > MAX_CORRECTIONS_CHARS
            ):
                corrections.pop(0)
            fields["corrections"] = json.dumps(corrections, ensure_ascii=False)[
                :MAX_CORRECTIONS_CHARS
            ]
        self.table.upsert_entity(fields)

    def save_case(self, trace_id: str, case: dict[str, Any]) -> str:
        from azure.storage.blob import ContentSettings

        case_id = trace_id
        audio = None
        tree = self.tree(trace_id)["root"]
        hearing = next((span for span in _walk(tree) if span["name"] == "speech_to_text"), None)
        media = (hearing or {}).get("input") or {}
        if isinstance(media, dict) and "media" in media:
            data, content_type = self.media(trace_id, media["media"])
            audio = f"evals/{case_id}"
            self.container.upload_blob(
                audio,
                data,
                overwrite=True,
                content_settings=ContentSettings(content_type=content_type),
            )
        row = {
            "PartitionKey": "e",
            "RowKey": case_id,
            "case": json.dumps(case, ensure_ascii=False),
            "audio": audio or "",
            "trace": trace_id,
        }
        self.cases.upsert_entity(row)
        self.mark(trace_id, "eval")
        return case_id

    def list_cases(self) -> list[dict[str, Any]]:
        return [
            json.loads(row["case"]) | {"id": row["RowKey"], "audio": bool(row.get("audio"))}
            for row in self.cases.list_entities()
        ]

    def _download(self, name: str, default_type: str) -> tuple[bytes, str]:
        blob = self.container.download_blob(name)
        return blob.readall(), blob.properties.content_settings.content_type or default_type

    def case_audio(self, case_id: str) -> tuple[bytes, str]:
        return self._download(f"evals/{case_id}", "audio/ogg")

    def delete_case(self, case_id: str) -> None:
        row = self.cases.get_entity("e", case_id)
        if row.get("audio"):
            self.container.delete_blob(row["audio"])
        self.cases.delete_entity("e", case_id)

    def clear(self, trace_id: str) -> None:
        self.table.get_entity(PARTITION, trace_id)
        self.table.upsert_entity(
            {
                "PartitionKey": PARTITION,
                "RowKey": trace_id,
                "flags": "",
                "flagged": False,
                "note": "",
            }
        )

    def page(
        self,
        after: str = "",
        limit: int = 50,
        where: Iterable[str] = (),
        keep: Callable[[dict[str, Any]], bool] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        clauses = [
            f"PartitionKey eq '{PARTITION}'",
            *([f"RowKey gt '{after}'"] if after else []),
            *where,
        ]
        found: list[dict[str, Any]] = []
        last = ""
        entities = self.table.query_entities(" and ".join(clauses), results_per_page=200)
        for scanned, row in enumerate(entities, 1):
            last = row["RowKey"]
            if keep is None or keep(row):
                found.append(row)
            if len(found) == limit or scanned == SCAN_LIMIT:
                return found, last
        return found, ""

    def since(self, day: str) -> list[dict[str, Any]]:
        return list(
            self.table.query_entities(f"PartitionKey eq '{PARTITION}' and created_utc ge '{day}'")
        )

    def row(self, trace_id: str) -> dict[str, Any]:
        return self.table.get_entity(PARTITION, trace_id)

    def tree(self, trace_id: str) -> dict[str, Any]:
        return json.loads(self.container.download_blob(f"{trace_id}/trace.json").readall())

    def media(self, trace_id: str, number: int | str) -> tuple[bytes, str]:
        return self._download(f"{trace_id}/{number}", "")

    def delete(self, trace_id: str) -> None:
        for name in self.container.list_blob_names(name_starts_with=f"{trace_id}/"):
            self.container.delete_blob(name)
        self.table.delete_entity(PARTITION, trace_id)

    def wipe(self) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        from falousi.store import delete_all_entities

        delete_all_entities(self.table)
        delete_all_entities(self.cases)
        try:
            names = list(self.container.list_blob_names())
        except ResourceNotFoundError:
            return
        for name in names:
            with contextlib.suppress(ResourceNotFoundError):
                self.container.delete_blob(name)


def connect() -> Sink:
    """Create a Sink connected to Azurite or Azure Storage via environment config."""
    from azure.data.tables import TableClient
    from azure.storage.blob import ContainerClient

    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Sink(
            TableClient.from_connection_string(connection, TABLE),
            ContainerClient.from_connection_string(connection, CONTAINER),
            TableClient.from_connection_string(connection, CASES),
        )
    from azure.identity import DefaultAzureCredential

    url, credential = os.environ["TABLES_ACCOUNT_URL"], DefaultAzureCredential()
    blobs = url.replace(".table.", ".blob.")
    return Sink(
        TableClient(url, TABLE, credential=credential),
        ContainerClient(blobs, CONTAINER, credential=credential),
        TableClient(url, CASES, credential=credential),
    )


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
                if offload is not None and getattr(sink, "last_save_ms", 0.0) > slow_threshold:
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


def _walk(span: dict[str, Any]) -> Generator[dict[str, Any]]:
    yield span
    for child in span.get("children", []):
        yield from _walk(child)


def percentile(values: list[int], share: float) -> int:
    """Nearest rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def stats(rows: list[dict[str, Any]], today: date, days: int) -> dict[str, Any]:
    """Dashboard metrics per Cairo day over `days` ending at `today`."""
    from falousi.dates import local_date

    names = [(today - timedelta(days=back)).isoformat() for back in range(days - 1, -1, -1)]
    volume: dict[str, dict[str, int]] = {
        day: dict.fromkeys((*SOURCES, "outsider"), 0) for day in names
    }
    day_cost: dict[str, dict[str, float]] = {day: defaultdict(float) for day in names}
    quality: dict[str, dict[str, int]] = {
        day: dict.fromkeys(("traces", "errors", "unknown", "corrected", "bad"), 0) for day in names
    }
    times: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        day = local_date(datetime.fromisoformat(row["created_utc"]))
        if day not in volume:
            continue
        if row.get("status") == "outsider":
            volume[day]["outsider"] += 1
            continue
        volume[day][row["source"]] = volume[day].get(row["source"], 0) + 1
        counts = quality[day]
        counts["traces"] += 1
        counts["errors"] += int(row.get("status") == "error")
        for name in ("unknown", "corrected", "bad"):
            counts[name] += int(name in row.get("flags", "").split(","))
        steps = json.loads(row.get("stepstats") or "{}")
        for name, (ms, usd) in steps.items():
            times[name].append(ms)
            day_cost[day][name] += usd
        other = row.get("usd", 0) - sum(usd for _, usd in steps.values())
        if other > 1e-9:
            day_cost[day]["other"] += other
        times[f"request · {row['source']}"].append(row.get("ms", 0))
    return {
        "days": names,
        "volume": [{"day": day} | volume[day] for day in names],
        "cost": [
            {"day": day, "total": round(sum(day_cost[day].values()), 6)}
            | {k: round(v, 6) for k, v in day_cost[day].items()}
            for day in names
        ],
        "quality": [{"day": day} | quality[day] for day in names],
        "speed": sorted(
            (
                {
                    "step": name,
                    "count": len(ms),
                    "p50": percentile(ms, 0.5),
                    "p95": percentile(ms, 0.95),
                }
                for name, ms in times.items()
            ),
            key=lambda item: -int(item["p95"]),
        ),
    }


def flag(name: str) -> None:
    """Flag the active trace."""
    traced = _trace.get()
    if traced is not None:
        traced.flags.add(name)


def mark(trace_id: str | None, flag_name: str, detail: dict[str, Any] | None = None) -> None:
    """Queue a flag onto an earlier trace when saved."""
    traced = _trace.get()
    if traced is not None and trace_id and trace_id != traced.id:
        payload = detail | {"by": traced.id} if detail else {"by": traced.id}
        traced.marks.append((trace_id, flag_name, traced.plain(payload)))


def searchable(text: str | None) -> None:
    traced = _trace.get()
    if traced is not None and text and text not in traced.text:
        traced.text.append(text)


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


def body(content_type: str | None, data: bytes | bytearray | None) -> Any:
    """Decode text/JSON trace bodies; summarize binary bodies by length."""
    if not data:
        return None
    ctype = (content_type or "").lower()
    if ctype.startswith("application/json"):
        with contextlib.suppress(ValueError):
            return json.loads(data)
    if ctype.startswith(TEXT_TYPES):
        return data.decode("utf-8", errors="replace")
    return {"type": ctype, "bytes": len(data)}


def headers(given: Mapping[str, str]) -> dict[str, str]:
    return {name.lower(): value for name, value in given.items() if name.lower() in KEPT_HEADERS}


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


def graph_topology(compiled: Any) -> dict[str, Any]:
    """Extract serializable LangGraph nodes and edges for TraceGraphView."""
    drawable = compiled.get_graph()
    nodes = [
        {
            "id": nid,
            "label": nid.replace("_", " ").title(),
            "type": "boundary" if nid in ("__start__", "__end__") else "node",
        }
        for nid in drawable.nodes
    ]
    edges = [
        {
            "source": edge.source,
            "target": edge.target,
            "conditional": bool(getattr(edge, "conditional", False)),
            "label": str(getattr(edge, "data", "") or ""),
        }
        for edge in drawable.edges
    ]
    return {"nodes": nodes, "edges": edges}


def record_graph_node_span(name: str, input_data: Any, output_data: Any) -> None:
    """Record one LangGraph step span into the active trace."""
    with step(name, "graph_node", input=input_data) as sp:
        sp.output = output_data
