import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api } from "../lib.js";
import { TraceDashboards } from "./TraceDashboards.jsx";
import { Badge, Button, EmptyState, Field, Icon, Input, Panel, Section, Select, Sheet, Skeleton } from "../ui.jsx";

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
  const { t } = useLanguage();
  const [selected, setSelected] = useState(openId || null);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [tab, setTab] = useState("list");
  if (selected) return <TraceDetail key={selected} id={selected} onBack={() => setSelected(null)} onOpen={setSelected} />;
  return (
    <div className="space-y-3">
      <div className="inline-flex rounded-md bg-raised border border-line p-0.5 gap-0.5">
        {["list", "dashboards"].map((name) => (
          <button
            key={name}
            type="button"
            onClick={() => setTab(name)}
            className={clsx(
              "pressable px-3 py-1 rounded text-xs font-medium",
              tab === name ? "bg-surface text-ink border border-line" : "text-muted hover:text-ink"
            )}
          >
            {t.tracesUi.dash.tabs[name]}
          </button>
        ))}
      </div>
      {tab === "list" ? <TraceList onOpen={setSelected} filters={filters} setFilters={setFilters} /> : <TraceDashboards />}
    </div>
  );
}

const EMPTY_FILTERS = { q: "", source: "", status: "", flag: "", from: "", to: "" };
const FLAG_TONE = { bad: "stop", corrected: "wait", failed: "stop", unknown: "wait", eval: "brand" };

function FlagBadges({ flags = [] }) {
  const { t } = useLanguage();
  return flags.map((name) => (
    <Badge key={name} tone={FLAG_TONE[name] || "neutral"}>
      {t.tracesUi.flags[name] || name}
    </Badge>
  ));
}

function TraceList({ onOpen, filters, setFilters }) {
  const { t, lang } = useLanguage();
  const u = t.tracesUi;
  const [rows, setRows] = useState(null);
  const [next, setNext] = useState("");
  const [draft, setDraft] = useState(filters.q);

  const load = useCallback(
    (after = "") => {
      const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
      if (after) params.set("after", after);
      const query = params.toString();
      api(`traces${query ? `?${query}` : ""}`)
        .then((res) => {
          setRows((old) => (after ? [...(old || []), ...(res.traces || [])] : res.traces || []));
          setNext(res.next || "");
        })
        .catch(() => setRows((old) => old || []));
    },
    [filters]
  );

  useEffect(() => {
    setRows(null);
    load();
  }, [load]);

  const set = (key) => (e) => setFilters((old) => ({ ...old, [key]: e.target.value }));
  const filtering = Object.values(filters).some(Boolean);

  return (
    <Section title={t.nav.traces} noPad>
      <form
        className="p-3 border-b border-line grid grid-cols-2 md:grid-cols-[minmax(0,3fr)_repeat(5,minmax(0,1fr))] gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setFilters((old) => ({ ...old, q: draft.trim() }));
        }}
      >
        <Input
          className="col-span-2 md:col-span-1"
          type="search"
          value={draft}
          placeholder={u.search}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => setFilters((old) => ({ ...old, q: draft.trim() }))}
        />
        <Select value={filters.source} onChange={set("source")} aria-label={u.source}>
          <option value="">{u.source}</option>
          {["telegram", "web", "email", "job"].map((name) => (
            <option key={name} value={name}>{name}</option>
          ))}
        </Select>
        <Select value={filters.status} onChange={set("status")} aria-label={u.statusLabel}>
          <option value="">{u.statusLabel}</option>
          {["ok", "error", "outsider"].map((name) => (
            <option key={name} value={name}>{u.status[name]}</option>
          ))}
        </Select>
        <Select value={filters.flag} onChange={set("flag")} aria-label={u.flagLabel}>
          <option value="">{u.flagLabel}</option>
          <option value="any">{u.anyFlag}</option>
          {["bad", "corrected", "failed", "unknown", "eval"].map((name) => (
            <option key={name} value={name}>{u.flags[name]}</option>
          ))}
        </Select>
        <Input type="date" numeric value={filters.from} onChange={set("from")} aria-label={u.from} title={u.from} />
        <Input type="date" numeric value={filters.to} onChange={set("to")} aria-label={u.to} title={u.to} />
        {filtering && (
          <div className="col-span-2 md:col-span-6">
            <Button
              variant="ghost"
              size="xs"
              onClick={() => {
                setDraft("");
                setFilters(EMPTY_FILTERS);
              }}
            >
              {u.clearFilters}
            </Button>
          </div>
        )}
      </form>
      {!rows ? (
        <div className="p-4"><Skeleton rows={6} /></div>
      ) : !rows.length ? (
        <div className="p-4"><EmptyState message={filtering ? u.noMatch : u.none} /></div>
      ) : (
        <div className="divide-y divide-rule">
          {rows.map((row) => (
            <button
              key={row.id}
              type="button"
              onClick={() => onOpen(row.id)}
              className="pressable w-full text-start px-4 py-3 hover-active flex flex-col gap-1.5"
            >
              <div className="flex items-center gap-2 flex-wrap">
                <Badge tone={STATUS_TONE[row.status]}>{u.status[row.status] || row.status}</Badge>
                <Badge tone="neutral">{row.source}</Badge>
                <FlagBadges flags={row.flags} />
                <span className="num text-[13px] font-semibold text-ink truncate" dir="ltr">{row.name}</span>
                <span className="ms-auto num text-xs text-muted" dir="ltr">
                  {row.ms} ms {money(row.usd)}
                </span>
              </div>
              <div className="flex items-center gap-3 text-xs text-muted">
                <span className="num shrink-0">{when(row.created_utc, lang)}</span>
                {row.reason && <span className="num" dir="ltr">{row.reason}</span>}
                {row.errors && <span className="num text-stop" dir="ltr">{row.errors}</span>}
                {row.note && <span className="text-ink truncate" dir="auto">“{row.note}”</span>}
              </div>
              {row.text && (
                <p className="text-[13px] text-ink line-clamp-2 whitespace-pre-line" dir="auto">
                  {row.text}
                </p>
              )}
            </button>
          ))}
        </div>
      )}
      {next && (
        <div className="p-3 border-t border-line">
          <Button variant="secondary" size="sm" onClick={() => load(next)}>
            {u.more}
          </Button>
        </div>
      )}
    </Section>
  );
}

function FlagSheet({ open, onClose, onSave }) {
  const { t } = useLanguage();
  const [note, setNote] = useState("");
  return (
    <Sheet open={open} onClose={onClose} title={t.tracesUi.flagIt}>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          onSave(note.trim());
        }}
      >
        <textarea
          value={note}
          maxLength={1000}
          rows={4}
          dir="auto"
          placeholder={t.tracesUi.notePlaceholder}
          onChange={(e) => setNote(e.target.value)}
          className="w-full rounded-md bg-surface border border-control px-3 py-2 text-[13px] text-ink"
        />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>{t.cancel}</Button>
          <Button type="submit">{t.save}</Button>
        </div>
      </form>
    </Sheet>
  );
}

const INTENTS = ["add", "income", "transfer", "person", "balance_check", "trade", "correct_last", "undo", "remaining", "ask", "unknown"];
const KINDS = ["", "free", "fixed", "goal", "income", "transfer", "to_person", "from_person"];

// The expected answer starts as what the parser said, or as your correction when the entry was changed later.
function draftCase(root, corrections) {
  const parse = flatten(root).find(({ span }) => span.name === "parse")?.span;
  if (!parse) return null;
  const out = parse.output || {};
  const items = out.items || [];
  let amounts = items.map((item) => item.amount);
  const fixed = (corrections || []).filter((change) => change.after && change.after.amount_pt !== undefined);
  if (fixed.length && items.length === 1) amounts = [fixed[fixed.length - 1].after.amount_pt / 100];
  return {
    text: parse.input?.text || "",
    intent: out.intent || "add",
    amounts: amounts.join(", "),
    date_offset_days: String(out.date_offset_days ?? 0),
    kind: items[0]?.kind || "",
  };
}

function EvalSheet({ open, draft, hasAudio, onClose, onSave }) {
  const { t } = useLanguage();
  const u = t.tracesUi;
  const [form, setForm] = useState(draft);
  const set = (key) => (e) => setForm((old) => ({ ...old, [key]: e.target.value }));
  return (
    <Sheet open={open} onClose={onClose} title={u.saveCase} subtitle={hasAudio ? u.withAudio : undefined}>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          const amounts = form.amounts.split(/[,،\s]+/).filter(Boolean).map(Number);
          onSave({ ...form, amounts, date_offset_days: Number(form.date_offset_days || 0), kind: form.kind || undefined });
        }}
      >
        <Field label={u.caseText}>
          <Input value={form.text} onChange={set("text")} required dir="auto" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={u.caseIntent}>
            <Select value={form.intent} onChange={set("intent")}>
              {INTENTS.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </Select>
          </Field>
          <Field label={u.caseKind}>
            <Select value={form.kind} onChange={set("kind")}>
              {KINDS.map((name) => (
                <option key={name} value={name}>{name || "—"}</option>
              ))}
            </Select>
          </Field>
          <Field label={u.caseAmounts}>
            <Input value={form.amounts} onChange={set("amounts")} numeric placeholder="50, 15" />
          </Field>
          <Field label={u.caseOffset}>
            <Input type="number" min="-7" max="0" step="1" numeric value={form.date_offset_days} onChange={set("date_offset_days")} />
          </Field>
        </div>
        <p className="text-xs text-muted">{u.caseHint}</p>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>{t.cancel}</Button>
          <Button type="submit">{t.save}</Button>
        </div>
      </form>
    </Sheet>
  );
}

function Corrections({ list, onOpen }) {
  const { t } = useLanguage();
  if (!list?.length) return null;
  return (
    <Section title={t.tracesUi.corrections} className="mb-3">
      <div className="space-y-3">
        {list.map((change, index) => {
          const before = change.before || {};
          const after = change.after;
          const keys = after
            ? Object.keys(after).filter((key) => JSON.stringify(after[key]) !== JSON.stringify(before[key]))
            : [];
          return (
            <div key={index} className="rounded-md border border-rule bg-raised p-3 space-y-2" dir="ltr">
              <div className="flex items-center gap-2 flex-wrap text-xs">
                <Badge tone="wait">
                  {change.undone_run ? t.tracesUi.runUndone : after ? t.tracesUi.edited : t.tracesUi.removed}
                </Badge>
                {before.note && <span className="text-ink" style={{ unicodeBidi: "plaintext" }}>{before.note}</span>}
                {change.by && (
                  <button type="button" className="pressable ms-auto text-brand num" onClick={() => onOpen(change.by)}>
                    {t.tracesUi.byTrace} →
                  </button>
                )}
              </div>
              {keys.length > 0 && (
                <dl className="grid grid-cols-[auto_minmax(0,1fr)_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs num">
                  {keys.map((key) => (
                    <div key={key} className="contents">
                      <dt className="text-muted">{key}</dt>
                      <dd className="text-stop line-through break-all">{JSON.stringify(before[key] ?? null)}</dd>
                      <dd className="text-ink break-all">{JSON.stringify(after[key])}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </div>
          );
        })}
      </div>
    </Section>
  );
}

function TraceDetail({ id, onBack, onOpen }) {
  const { t, lang } = useLanguage();
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState("0");
  const [sheetOpen, setSheetOpen] = useState(false);
  const [flagging, setFlagging] = useState(false);
  const [casing, setCasing] = useState(false);

  const reload = useCallback(() => {
    api(`traces/${id}`)
      .then(setData)
      .catch(() => setData({ missing: true }));
  }, [id]);

  useEffect(() => reload(), [reload]);

  async function flag(note) {
    try {
      await api(`traces/${id}/flag`, { method: "POST", body: { note } });
      setFlagging(false);
      reload();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function saveCase(form) {
    try {
      await api(`traces/${id}/eval`, { method: "POST", body: form });
      toast.success(t.tracesUi.caseSaved);
      setCasing(false);
      reload();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function clearFlags() {
    try {
      await api(`traces/${id}/flag`, { method: "DELETE" });
      reload();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  const rows = useMemo(() => flatten(data?.root), [data]);
  const total = Math.max(1, data?.root?.ms || 1);
  const current = rows.find((row) => row.key === picked)?.span;
  const draft = useMemo(() => (data?.root ? draftCase(data.root, data.trace?.corrections) : null), [data]);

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
          <FlagBadges flags={data.trace.flags} />
          {data.trace.note && <span className="text-xs text-ink" dir="auto">“{data.trace.note}”</span>}
        </>
      )}
      <span className="ms-auto" />
      {data?.trace?.flags?.length > 0 && (
        <Button variant="ghost" size="sm" onClick={clearFlags}>
          {t.tracesUi.clearFlag}
        </Button>
      )}
      {draft && (
        <Button variant="secondary" size="sm" onClick={() => setCasing(true)}>
          {t.tracesUi.saveCase}
        </Button>
      )}
      {draft && (
        <EvalSheet
          key={String(casing)}
          open={casing}
          draft={draft}
          hasAudio={rows.some(({ span }) => span.name === "speech_to_text")}
          onClose={() => setCasing(false)}
          onSave={saveCase}
        />
      )}
      {data?.trace && (
        <Button variant="secondary" size="sm" onClick={() => setFlagging(true)}>
          👎 {t.tracesUi.flagIt}
        </Button>
      )}
      <FlagSheet key={String(flagging)} open={flagging} onClose={() => setFlagging(false)} onSave={flag} />
      <Button variant="danger" size="sm" onClick={remove}>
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
      <Corrections list={data.trace.corrections} onOpen={onOpen} />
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
                    <span className="num text-xs text-ink truncate" title={span.name}>{label(span)}</span>
                    <span className="num text-[10px] text-faint shrink-0">{span.kind}</span>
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
        <Sheet open={sheetOpen && Boolean(current)} onClose={() => setSheetOpen(false)} title={current ? label(current) : ""} maxWidth="max-w-2xl">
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
      <Section title={label(span)} description={span.kind === "http" ? span.name : undefined}>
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
  const { t } = useLanguage();
  const [raw, setRaw] = useState(false);
  if (value === null || value === undefined || value === "") return null;
  const media = mediaIn(value);
  return (
    <Section
      title={title}
      action={
        typeof value === "object" && (
          <button type="button" onClick={() => setRaw((v) => !v)} className="pressable text-xs text-muted hover:text-ink num">
            {raw ? t.tracesUi.readable : "JSON"}
          </button>
        )
      }
    >
      {media.map((item) => {
        const src = `/api/traces/${traceId}/media/${item.media}`;
        if (item.type.startsWith("audio/")) return <audio key={item.media} controls preload="none" src={src} className="w-full mb-2" />;
        if (item.type.startsWith("image/")) return <img key={item.media} src={src} alt="" className="max-h-96 rounded border border-line mb-2" />;
        return null;
      })}
      <div className="max-h-[36rem] overflow-auto" dir="ltr">
        {raw ? (
          <pre className="whitespace-pre-wrap break-words num text-xs text-ink" dir="ltr">
            {JSON.stringify(value, null, 2)}
          </pre>
        ) : (
          <Readable value={value} />
        )}
      </div>
    </Section>
  );
}

// LangSmith-style reading: model calls as role-labelled messages, everything else as labelled values.

function parsedJson(value) {
  if (typeof value !== "string") return null;
  const text = value.trim();
  if (!(text.startsWith("{") || text.startsWith("["))) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function isMedia(value) {
  return value && typeof value === "object" && typeof value.media === "number" && value.type;
}

function messagesOf(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  if (Array.isArray(value.messages) && value.messages.every((m) => m && m.role)) return value.messages;
  if (Array.isArray(value.choices)) return value.choices.map((c) => ({ role: "assistant", ...(c.message || {}) }));
  if (value.instructions !== undefined || Array.isArray(value.input)) {
    const input = Array.isArray(value.input) ? value.input : [{ role: "user", content: value.input }];
    return [...(value.instructions ? [{ role: "system", content: value.instructions }] : []), ...input];
  }
  if (Array.isArray(value.output) && value.output.length && value.output.every((item) => item && item.type)) return value.output;
  return null;
}

const ROLE_TONE = { system: "neutral", user: "brand", assistant: "ok", tool: "wait", function_call: "wait", function_call_output: "neutral" };

function Message({ message }) {
  const kind = message.role || message.type;
  if (message.type === "reasoning") return null; // encrypted, nothing to read
  let body = message.content;
  let title = kind;
  if (message.type === "function_call") {
    title = `tool call · ${message.name}`;
    body = parsedJson(message.arguments) ?? message.arguments;
  } else if (message.type === "function_call_output") {
    title = "tool result";
    body = parsedJson(message.output) ?? message.output;
  } else if (Array.isArray(body)) {
    body = body.map((part) => (part.type === "image_url" || part.type === "input_image" ? "[image]" : part.text ?? part)).join("\n");
  }
  const calls = message.tool_calls || [];
  const badge = <Badge tone={ROLE_TONE[message.type] || ROLE_TONE[kind] || "neutral"}>{title}</Badge>;
  const hasBody = body !== null && body !== undefined && body !== "";
  if (kind === "system" && typeof body === "string" && body.length > 300) {
    return (
      <details className="rounded-md border border-rule bg-raised p-3" dir="ltr">
        <summary className="cursor-pointer flex items-center gap-2 min-w-0">
          {badge}
          <span className="text-xs text-muted truncate" dir="auto">{body.slice(0, 120)}</span>
        </summary>
        <div className="mt-2">
          <Readable value={body} depth={1} />
        </div>
      </details>
    );
  }
  return (
    <div className="rounded-md border border-rule bg-raised p-3 space-y-2" dir="ltr">
      <div>{badge}</div>
      {hasBody && <Readable value={body} depth={1} />}
      {calls.map((call) => (
        <div key={call.id} className="space-y-1">
          <Badge tone="wait">tool call · {call.function?.name}</Badge>
          <Readable value={parsedJson(call.function?.arguments) ?? call.function?.arguments} depth={1} />
        </div>
      ))}
    </div>
  );
}

const SETTING_KEYS = ["model", "reasoning_effort", "temperature", "store", "timeout"];

function Readable({ value, depth = 0 }) {
  const asJson = parsedJson(value);
  if (asJson !== null) return <Readable value={asJson} depth={depth} />;
  if (value === null || value === undefined || value === "") return <span className="text-faint">—</span>;
  if (typeof value !== "object") {
    return (
      <div className="whitespace-pre-wrap break-words text-[13px] text-ink text-left" style={{ unicodeBidi: "plaintext" }}>
        {String(value)}
      </div>
    );
  }
  if (isMedia(value)) {
    return (
      <span className="text-xs text-muted num">
        [{value.type} · {value.bytes} bytes]
      </span>
    );
  }

  const messages = depth === 0 && messagesOf(value);
  if (messages) {
    const settings = SETTING_KEYS.filter((key) => value[key] !== undefined && typeof value[key] !== "object");
    const tools = (value.tools || []).map((tool) => tool.name || tool.function?.name).filter(Boolean);
    const usage = value.usage ? Object.entries(value.usage).filter(([, n]) => typeof n === "number") : [];
    return (
      <div className="space-y-2">
        {(settings.length > 0 || tools.length > 0 || usage.length > 0) && (
          <div className="flex flex-wrap gap-1.5 num" dir="ltr">
            {settings.map((key) => (
              <Badge key={key} tone="neutral">
                {key}: {String(value[key])}
              </Badge>
            ))}
            {tools.length > 0 && <Badge tone="neutral">tools: {tools.join(", ")}</Badge>}
            {usage.map(([key, n]) => (
              <Badge key={key} tone="neutral">
                {key}: {n}
              </Badge>
            ))}
          </div>
        )}
        {messages.map((message, index) => (
          <Message key={index} message={message} />
        ))}
      </div>
    );
  }

  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-faint">—</span>;
    if (value.every((item) => item === null || typeof item !== "object")) {
      return (
        <span className="text-[13px] text-ink" dir="auto">
          {value.join("، ")}
        </span>
      );
    }
    return (
      <ol className="space-y-2">
        {value.map((item, index) => (
          <li key={index} className="ps-3 border-s-2 border-rule">
            <Readable value={item} depth={depth + 1} />
          </li>
        ))}
      </ol>
    );
  }

  const entries = Object.entries(value);
  if (entries.length === 0) return <span className="text-faint">—</span>;
  return (
    <dl className="grid grid-cols-[minmax(6rem,auto)_minmax(0,1fr)] gap-x-4 gap-y-1.5">
      {entries.map(([key, item]) => (
        <div key={key} className="contents">
          <dt className="text-xs text-muted num pt-0.5" dir="ltr">
            {key}
          </dt>
          <dd className="min-w-0">
            <Readable value={item} depth={depth + 1} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function label(span) {
  if (span.kind !== "http") return span.name;
  const rest = span.name.split(" ")[1] || "";
  const host = rest.split("/")[0];
  if (host.includes("openai.azure.com")) return `LLM · ${rest.split("/").slice(-2).join("/")}`;
  if (host.includes("cognitiveservices")) return "Speech API";
  if (host.includes("telegram.org")) return rest.includes("/file/") ? "Telegram · download" : `Telegram · ${rest.split("/").pop()}`;
  return span.name;
}
