"""Request traces for the owner: one tree of steps per request, with full content (docs/DECISIONS.md, 2026-11-04).

A trace keeps transcripts, amounts, audio and screenshots, forever. It must never keep a secret: every known secret
value is scrubbed from every string, and only allowlisted headers are kept. Tracing never breaks a request: with no
trace running every call here is a no-op, and a failed save is logged by error class only.
"""

import json
import logging
import os
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import uuid4

from falousi import dates

log = logging.getLogger(__name__)
TABLE = CONTAINER = "traces"
PARTITION = "x"
SECRET_SETTINGS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "FOUNDRY_API_KEY",
    "WEB_SESSION_SECRET",
    "WEB_PASSWORD_HASH",
    "INBOUND_EMAIL_SECRET",
    "TABLES_CONNECTION",
    "APPLICATIONINSIGHTS_CONNECTION_STRING",
)
KEPT_HEADERS = {"content-type", "content-length", "x-message-id", "x-seconds", "x-lang", "origin", "user-agent"}
TEXT_TYPES = ("application/json", "text/", "application/x-www-form-urlencoded")
# Screenshots sent to the model are kept once, as the reader step's media, not again inside the request text.
DATA_URL = re.compile(r"(data:[\w/+.-]+;base64,)[A-Za-z0-9+/=]+")
MAX_TEXT = 4000
MAX_WRITES = 200
MAX_CORRECTIONS_CHARS = 30_000
SCAN_LIMIT = 5000
FLAGS = ("bad", "corrected", "failed", "unknown")
TRACE_ID = re.compile(r"\d{13}-[0-9a-f]{8}")

_trace = ContextVar("trace", default=None)
_span = ContextVar("span", default=None)


class Media:
    """Bytes worth keeping as a file: audio, a screenshot."""

    def __init__(self, data, content_type):
        self.data, self.content_type = bytes(data), content_type or "application/octet-stream"


class Span:
    def __init__(self, name, kind, fields, start):
        self.name, self.kind, self.fields = name, kind, dict(fields)
        self.input = self.output = self.error = None
        self.children = []
        self.start = start
        self.ms = None


class Trace:
    def __init__(self, source, name, parent):
        from falousi.store import time_key  # here, because store imports this module

        now = datetime.now(UTC)
        self.id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        self.source, self.parent, self.created = source, parent, now
        self.started = time.perf_counter()
        self.root = Span(name, "request", {}, 0)
        self.media, self.text, self.writes, self.models = [], [], [], set()
        self.usd, self.outsider = 0.0, ""
        self.flags, self.marks = set(), []
        self.secrets = [os.environ[name] for name in SECRET_SETTINGS if len(os.environ.get(name, "")) >= 8]

    def now_ms(self):
        return round((time.perf_counter() - self.started) * 1000)

    def scrub(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "[secret]")
        return DATA_URL.sub(r"\1[kept as step media]", text)

    def plain(self, value):
        """JSON-ready copy with secrets scrubbed. Media becomes a reference to its file."""
        if isinstance(value, Media):
            self.media.append(value)
            return {"media": len(self.media) - 1, "type": value.content_type, "bytes": len(value.data)}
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

    def _span_doc(self, span):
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

    def spans(self, span=None):
        span = span or self.root
        yield span
        for child in span.children:
            yield from self.spans(child)

    def worth_saving(self):
        """Page loads, cached translations and idle ticks leave nothing: no outbound call, no write, no error."""
        return bool(self.outsider or self.marks) or any(span.kind in ("http", "write") or span.error for span in self.spans())

    def document(self):
        return {"id": self.id, "source": self.source, "parent": self.parent, "created_utc": self.created.isoformat(), "root": self._span_doc(self.root)}

    def index(self):
        """The searchable row. An outsider's row holds when and why, never what they sent."""
        errors = sorted({span.error for span in self.spans() if span.error})
        row = {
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
        }


class Sink:
    """Where traces go: an index row in the `traces` table, the tree and media in the `traces` blob container."""

    def __init__(self, table, container):
        self.table, self.container = table, container

    def create(self):
        """For local storage. In Azure the runbook creates them."""
        from azure.core.exceptions import ResourceExistsError

        for create in (self.table.create_table, self.container.create_container):
            try:
                create()
            except ResourceExistsError:
                pass

    def save(self, trace):
        from azure.storage.blob import ContentSettings

        if not trace.outsider:
            document = json.dumps(trace.document(), ensure_ascii=False).encode("utf-8")  # fills trace.media
            for number, media in enumerate(trace.media):
                self.container.upload_blob(
                    f"{trace.id}/{number}", media.data, overwrite=True, content_settings=ContentSettings(content_type=media.content_type)
                )
            self.container.upload_blob(
                f"{trace.id}/trace.json", document, overwrite=True, content_settings=ContentSettings(content_type="application/json")
            )
        self.table.upsert_entity(trace.index())  # last, so every listed trace has its tree
        for trace_id, flag, detail in trace.marks:
            try:
                self.mark(trace_id, flag, detail)
            except Exception as error:  # noqa: BLE001
                log.error("trace mark failed: %s", type(error).__name__)

    # Flags. A flag only adds to the index row; the tree is never rewritten.

    def mark(self, trace_id, flag, detail=None, note=None):
        row = self.table.get_entity(PARTITION, trace_id)
        flags = {name for name in row.get("flags", "").split(",") if name} | {flag}
        fields = {"PartitionKey": PARTITION, "RowKey": trace_id, "flags": ",".join(sorted(flags)), "flagged": True}
        if note is not None:
            fields["note"] = note
        if detail is not None:
            corrections = json.loads(row.get("corrections") or "[]") + [detail]
            while len(corrections) > 1 and len(json.dumps(corrections, ensure_ascii=False)) > MAX_CORRECTIONS_CHARS:
                corrections.pop(0)  # keep the newest
            fields["corrections"] = json.dumps(corrections, ensure_ascii=False)[:MAX_CORRECTIONS_CHARS]
        self.table.upsert_entity(fields)

    def clear(self, trace_id):
        """Reviewed: flags and note go, the correction history stays."""
        self.table.get_entity(PARTITION, trace_id)  # 404 for a trace that does not exist
        self.table.upsert_entity({"PartitionKey": PARTITION, "RowKey": trace_id, "flags": "", "flagged": False, "note": ""})

    # Reading, for the viewer. Ids are checked against TRACE_ID by the caller.

    def page(self, after="", limit=50, where=(), keep=None):
        """Newest first, up to `limit` rows older than `after` that pass `where` (OData, from checked values) and `keep`.

        Returns (rows, next). Text search runs in Python over index rows only.
        ponytail: a search scans at most SCAN_LIMIT rows per page; add a search index if years of traces make that slow."""
        clauses = [f"PartitionKey eq '{PARTITION}'", *([f"RowKey gt '{after}'"] if after else []), *where]
        found, last = [], ""
        for scanned, row in enumerate(self.table.query_entities(" and ".join(clauses), results_per_page=200), 1):
            last = row["RowKey"]
            if keep is None or keep(row):
                found.append(row)
            if len(found) == limit or scanned == SCAN_LIMIT:
                return found, last
        return found, ""

    def row(self, trace_id):
        return self.table.get_entity(PARTITION, trace_id)

    def tree(self, trace_id):
        return json.loads(self.container.download_blob(f"{trace_id}/trace.json").readall())

    def media(self, trace_id, number):
        blob = self.container.download_blob(f"{trace_id}/{number}")
        return blob.readall(), blob.properties.content_settings.content_type or ""

    def delete(self, trace_id):
        for name in self.container.list_blob_names(name_starts_with=f"{trace_id}/"):
            self.container.delete_blob(name)
        self.table.delete_entity(PARTITION, trace_id)


def connect():
    from azure.data.tables import TableClient
    from azure.storage.blob import ContainerClient

    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Sink(TableClient.from_connection_string(connection, TABLE), ContainerClient.from_connection_string(connection, CONTAINER))
    from azure.identity import DefaultAzureCredential

    url, credential = os.environ["TABLES_ACCOUNT_URL"], DefaultAzureCredential()
    blobs = url.replace(".table.", ".blob.")
    return Sink(TableClient(url, TABLE, credential=credential), ContainerClient(blobs, CONTAINER, credential=credential))


@contextmanager
def request(sink, source, name, input=None, parent=""):
    """The root of one trace. Saved when it ends, after the work and the reply, whatever happened."""
    trace = Trace(source, name, parent)
    if sink is None:
        yield trace  # detached: nothing records into it and it is never saved
        return
    trace.root.input = input
    tokens = _trace.set(trace), _span.set(trace.root)
    try:
        yield trace
    except BaseException as error:
        trace.root.error = type(error).__name__
        raise
    finally:
        trace.root.ms = trace.now_ms()
        _span.reset(tokens[1])
        _trace.reset(tokens[0])
        if trace.worth_saving():
            try:
                sink.save(trace)
            except Exception as error:  # noqa: BLE001
                log.error("trace save failed: %s", type(error).__name__)


@contextmanager
def step(name, kind="step", input=None, **fields):
    """A child step. Set `.output` on what it yields. An exception passing through is recorded by class."""
    trace, parent = _trace.get(), _span.get()
    span = Span(name, kind, fields, trace.now_ms() if trace else 0)
    span.input = input
    if trace is None:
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
        span.ms = trace.now_ms() - span.start
        _span.reset(token)


def write(table, row, action, fields=None):
    trace = _trace.get()
    if trace is None:
        return
    trace.writes.append(f"{table}/{row}")
    span = Span(f"{action} {table}/{row}", "write", {}, trace.now_ms())
    span.input, span.ms = fields, 0
    _span.get().children.append(span)


def cost(deployment, tokens_in, tokens_out, usd):
    trace, span = _trace.get(), _span.get()
    if trace is None:
        return
    trace.usd += usd
    trace.models.add(deployment)
    for key, value in (("tokens_in", tokens_in), ("tokens_out", tokens_out), ("usd", usd)):
        span.fields[key] = span.fields.get(key, 0) + value
    span.fields["model"] = deployment


def flag(name):
    """Flag the running trace, such as unknown when the parser gave up."""
    trace = _trace.get()
    if trace is not None:
        trace.flags.add(name)


def mark(trace_id, flag, detail=None):
    """Flag another, earlier trace when this one changes what it made. Applied when this trace is saved."""
    trace = _trace.get()
    if trace is not None and trace_id and trace_id != trace.id:
        trace.marks.append((trace_id, flag, trace.plain(detail | {"by": trace.id}) if detail else {"by": trace.id}))


def searchable(text):
    trace = _trace.get()
    if trace is not None and text and text not in trace.text:
        trace.text.append(text)


def label(name):
    """Name the trace by what it turned out to be, such as voice or command."""
    trace = _trace.get()
    if trace is not None:
        trace.root.name = name


def outsider(reason):
    """Keep only when and why: an outsider's content never reaches storage."""
    trace = _trace.get()
    if trace is not None:
        trace.outsider = reason


def current_id():
    trace = _trace.get()
    return trace.id if trace else ""


def body(content_type, data):
    """Text bodies as text or JSON. Binary bodies by size only: steps keep the media that matters."""
    if not data:
        return None
    content_type = (content_type or "").lower()
    if content_type.startswith("application/json"):
        try:
            return json.loads(data)
        except ValueError:
            pass
    if content_type.startswith(TEXT_TYPES):
        return data.decode("utf-8", errors="replace")
    return {"type": content_type, "bytes": len(data)}


def headers(given):
    return {name.lower(): value for name, value in given.items() if name.lower() in KEPT_HEADERS}


def watch(http):
    """Every outbound call on this client (Foundry, speech, Telegram) becomes a step with both bodies."""
    http.event_hooks = {"request": [_http_sent], "response": [_http_step]}


def _http_sent(request):
    request.extensions["falousi_sent"] = time.perf_counter()  # not "trace": httpcore uses that key


def _http_step(response):
    trace = _trace.get()
    if trace is None:
        return
    try:
        response.read()
        request = response.request
        took = round((time.perf_counter() - request.extensions.get("falousi_sent", time.perf_counter())) * 1000)
        span = Span(f"{request.method} {request.url.host}{request.url.path}", "http", {"status": response.status_code}, trace.now_ms() - took)
        span.ms = took
        sent_type = request.headers.get("content-type", "")
        span.input = body(sent_type, request.content) if sent_type.startswith(TEXT_TYPES) else {"type": sent_type, "bytes": int(request.headers.get("content-length") or 0)}
        span.output = body(response.headers.get("content-type", ""), response.content)
        _span.get().children.append(span)
    except Exception as error:  # noqa: BLE001
        log.error("trace http step failed: %s", type(error).__name__)
