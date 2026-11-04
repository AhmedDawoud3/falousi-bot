import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api } from "../lib.js";
import { Badge, Button, EmptyState, Icon, Panel, Section, Sheet, Skeleton } from "../ui.jsx";

// Trace content is the owner's own data and model text: it is always shown as plain text, never as HTML,
// and never passed through the translator (that would send it to a model).

const STATUS_TONE = { ok: "ok", error: "stop", outsider: "wait" };
const KIND_DOT = {
  request: "bg-ink",
  model: "bg-brand",
  agent: "bg-brand",
  tool: "bg-wait",
  http: "bg-faint",
  write: "bg-muted",
  step: "bg-muted",
};

function when(utc, lang) {
  if (!utc) return "";
  return new Date(utc).toLocaleString(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", {
    timeZone: "Africa/Cairo",
    dateStyle: "medium",
    timeStyle: "medium",
  });
}

function money(usd) {
  return usd ? `$${Number(usd).toFixed(usd < 0.01 ? 4 : 3)}` : "";
}

function flatten(span, depth = 0, out = []) {
  if (!span) return out;
  out.push({ span, depth, key: `${out.length}` });
  for (const child of span.children || []) flatten(child, depth + 1, out);
  return out;
}

function mediaIn(value, out = []) {
  if (value && typeof value === "object") {
    if (typeof value.media === "number" && value.type) out.push(value);
    else Object.values(value).forEach((item) => mediaIn(item, out));
  }
  return out;
}

function emailOf(span) {
  const sent = span?.input?.body;
  if (span?.name?.includes("/api/inbound/") && sent && typeof sent.body === "string") return sent;
  if (span?.name === "read_email" && span.input && typeof span.input.body === "string") return span.input;
  return null;
}

export function Traces({ openId }) {
  const [selected, setSelected] = useState(openId || null);
  return selected ? (
    <TraceDetail id={selected} onBack={() => setSelected(null)} />
  ) : (
    <TraceList onOpen={setSelected} />
  );
}

function TraceList({ onOpen }) {
  const { t, lang } = useLanguage();
  const [rows, setRows] = useState(null);
  const [next, setNext] = useState("");

  const load = useCallback((after = "") => {
    api(`traces${after ? `?after=${after}` : ""}`)
      .then((res) => {
        setRows((old) => (after ? [...(old || []), ...(res.traces || [])] : res.traces || []));
        setNext(res.next || "");
      })
      .catch(() => setRows((old) => old || []));
  }, []);

  useEffect(() => load(), [load]);

  if (!rows) return <Panel><Skeleton rows={6} /></Panel>;
  if (!rows.length) return <Panel><EmptyState message={t.tracesUi.none} /></Panel>;

  return (
    <Section title={t.nav.traces} noPad>
      <div className="divide-y divide-rule">
        {rows.map((row) => (
          <button
            key={row.id}
            type="button"
            onClick={() => onOpen(row.id)}
            className="pressable w-full text-start px-4 py-3 hover-active flex flex-col gap-1.5"
          >
            <div className="flex items-center gap-2 flex-wrap">
              <Badge tone={STATUS_TONE[row.status]}>{t.tracesUi.status[row.status] || row.status}</Badge>
              <Badge tone="neutral">{row.source}</Badge>
              <span className="num text-[13px] font-semibold text-ink truncate" dir="ltr">{row.name}</span>
              <span className="ms-auto num text-xs text-muted" dir="ltr">
                {row.ms} ms {money(row.usd)}
              </span>
            </div>
            <div className="flex items-center gap-3 text-xs text-muted">
              <span className="num shrink-0">{when(row.created_utc, lang)}</span>
              {row.reason && <span className="num" dir="ltr">{row.reason}</span>}
              {row.errors && <span className="num text-stop" dir="ltr">{row.errors}</span>}
            </div>
            {row.text && (
              <p className="text-[13px] text-ink line-clamp-2 whitespace-pre-line" dir="auto">
                {row.text}
              </p>
            )}
          </button>
        ))}
      </div>
      {next && (
        <div className="p-3 border-t border-line">
          <Button variant="secondary" size="sm" onClick={() => load(next)}>
            {t.tracesUi.more}
          </Button>
        </div>
      )}
    </Section>
  );
}

function TraceDetail({ id, onBack }) {
  const { t, lang } = useLanguage();
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState("0");
  const [sheetOpen, setSheetOpen] = useState(false);

  useEffect(() => {
    api(`traces/${id}`)
      .then(setData)
      .catch(() => setData({ missing: true }));
  }, [id]);

  const rows = useMemo(() => flatten(data?.root), [data]);
  const total = Math.max(1, data?.root?.ms || 1);
  const current = rows.find((row) => row.key === picked)?.span;

  async function remove() {
    if (!window.confirm(t.tracesUi.deleteAsk)) return;
    try {
      await api(`traces/${id}`, { method: "DELETE" });
      toast.success(t.tracesUi.deleted);
      onBack();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  const header = (
    <div className="flex items-center gap-2 flex-wrap mb-3">
      <Button variant="secondary" size="sm" onClick={onBack}>
        <span aria-hidden="true" className="rtl:rotate-180 inline-block">←</span>
        <span>{t.tracesUi.back}</span>
      </Button>
      {data?.trace && (
        <>
          <Badge tone={STATUS_TONE[data.trace.status]}>{t.tracesUi.status[data.trace.status] || data.trace.status}</Badge>
          <span className="num text-[13px] font-semibold text-ink" dir="ltr">{data.trace.name}</span>
          <span className="num text-xs text-muted">{when(data.trace.created_utc, lang)}</span>
          <span className="num text-xs text-muted" dir="ltr">
            {data.trace.ms} ms · {data.trace.steps} {t.tracesUi.steps} {money(data.trace.usd)}
          </span>
        </>
      )}
      <Button variant="danger" size="sm" className="ms-auto" onClick={remove}>
        <Icon name="trash" className="w-3.5 h-3.5" />
        {t.delete}
      </Button>
    </div>
  );

  if (!data) return <Panel><Skeleton rows={8} /></Panel>;
  if (data.missing) return <>{header}<Panel><EmptyState message={t.tracesUi.none} /></Panel></>;
  if (!data.root) {
    return (
      <>
        {header}
        <Panel>
          <p className="text-[13px] text-muted">{t.tracesUi.outsider}</p>
          <p className="num text-[13px] text-ink mt-1" dir="ltr">{data.trace.reason}</p>
        </Panel>
      </>
    );
  }

  return (
    <>
      {header}
      <div className="grid grid-cols-1 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] gap-4 items-start">
        <Panel noPad className="overflow-hidden">
          <ol dir="ltr">
            {rows.map(({ span, depth, key }) => (
              <li key={key}>
                <button
                  type="button"
                  onClick={() => {
                    setPicked(key);
                    setSheetOpen(true);
                  }}
                  className={clsx(
                    "pressable w-full text-start px-3 py-1.5 flex flex-col gap-1 border-b border-rule",
                    key === picked ? "bg-active" : "hover-active"
                  )}
                  style={{ paddingInlineStart: `${12 + depth * 14}px` }}
                >
                  <span className="flex items-center gap-2 min-w-0" dir="ltr">
                    <span className={clsx("w-2 h-2 rounded-full shrink-0", span.error ? "bg-stop" : KIND_DOT[span.kind] || "bg-muted")} />
                    <span className="num text-xs text-ink truncate">{span.name}</span>
                    <span className="ms-auto num text-[11px] text-muted shrink-0">{span.ms ?? 0} ms</span>
                  </span>
                  <span className="block h-1 rounded bg-raised border border-rule relative">
                    <span
                      className={clsx("absolute inset-y-0 rounded", span.error ? "bg-stop" : "bg-brand")}
                      style={{
                        left: `${Math.min(100, ((span.start_ms || 0) / total) * 100)}%`,
                        width: `${Math.max(1, ((span.ms || 0) / total) * 100)}%`,
                      }}
                    />
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </Panel>
        <div className="hidden md:block">
          <SpanDetail traceId={id} span={current} />
        </div>
      </div>
      <div className="md:hidden">
        <Sheet open={sheetOpen && Boolean(current)} onClose={() => setSheetOpen(false)} title={current?.name || ""} maxWidth="max-w-2xl">
          <SpanDetail traceId={id} span={current} />
        </Sheet>
      </div>
    </>
  );
}

function SpanDetail({ traceId, span }) {
  const { t } = useLanguage();
  if (!span) return <Panel><EmptyState message={t.tracesUi.pick} /></Panel>;
  const email = emailOf(span);
  const fields = { kind: span.kind, ms: span.ms, start_ms: span.start_ms, ...span.fields, ...(span.error ? { error: span.error } : {}) };

  return (
    <div className="space-y-3">
      <Section title={span.name}>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs num" dir="ltr">
          {Object.entries(fields).map(([key, value]) => (
            <div key={key} className="contents">
              <dt className="text-muted">{key}</dt>
              <dd className={clsx("text-ink break-all", key === "error" && "text-stop")}>{String(value ?? "")}</dd>
            </div>
          ))}
        </dl>
      </Section>
      {email && <EmailCard email={email} />}
      <ValueBlock title={t.tracesUi.input} value={span.input} traceId={traceId} />
      <ValueBlock title={t.tracesUi.output} value={span.output} traceId={traceId} />
    </div>
  );
}

function EmailCard({ email }) {
  const { t } = useLanguage();
  return (
    <Section title={t.tracesUi.email}>
      <div className="space-y-1 text-xs" dir="auto">
        {email.from && <div className="num text-muted" dir="ltr">{email.from}</div>}
        {email.subject && <div className="text-[13px] font-semibold text-ink">{email.subject}</div>}
        {email.authentication_results && (
          <div className="num text-faint break-all" dir="ltr">{email.authentication_results}</div>
        )}
      </div>
      <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap break-words text-[13px] text-ink" dir="auto">
        {email.body}
      </pre>
    </Section>
  );
}

function ValueBlock({ title, value, traceId }) {
  if (value === null || value === undefined) return null;
  const media = mediaIn(value);
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return (
    <Section title={title}>
      {media.map((item) => {
        const src = `/api/traces/${traceId}/media/${item.media}`;
        if (item.type.startsWith("audio/")) return <audio key={item.media} controls preload="none" src={src} className="w-full mb-2" />;
        if (item.type.startsWith("image/")) return <img key={item.media} src={src} alt="" className="max-h-96 rounded border border-line mb-2" />;
        return null;
      })}
      <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap break-words num text-xs text-ink" dir={typeof value === "string" ? "auto" : "ltr"}>
        {text}
      </pre>
    </Section>
  );
}
