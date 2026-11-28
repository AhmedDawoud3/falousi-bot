import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import clsx from "clsx";
import { toast } from "sonner";
import { api } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { formatNumber } from "../lib/money.js";
import {
  Badge,
  Button,
  EmptyState,
  ErrorBlock,
  Field,
  Input,
  PageHeader,
  Panel,
  PanelHeader,
  Segmented,
  Select,
  Sheet,
  SkeletonRows,
  UnderlineTabs,
} from "../components/ui.jsx";
import { TraceDashboards } from "./TraceDashboards.jsx";

const TraceGraphView = lazy(() =>
  import("../components/TraceGraphView.jsx").then((m) => ({ default: m.TraceGraphView })),
);

const TRACE_SOURCES = ["telegram", "web", "email", "job"];
const TRACE_STATUSES = ["ok", "error", "outsider"];
const TRACE_FLAGS = ["bad", "corrected", "failed", "unknown", "eval"];
const EVAL_INTENTS = [
  "add",
  "income",
  "transfer",
  "person",
  "balance_check",
  "trade",
  "correct_last",
  "undo",
  "remaining",
  "ask",
  "request",
  "unknown",
];
const FORM_KINDS = ["free", "fixed", "goal", "refund", "income", "transfer", "to_person", "from_person"];

function statusTone(status) {
  if (status === "error") return "negative";
  if (status === "outsider") return "warning";
  return "positive";
}

function flagTone(flag) {
  if (flag === "bad" || flag === "failed") return "negative";
  if (flag === "unknown") return "warning";
  if (flag === "eval") return "positive";
  if (flag === "corrected") return "brand";
  return "neutral";
}

function collectMediaRefs(value, seen = new Set()) {
  const out = [];
  if (!value || typeof value !== "object") return out;
  if (Array.isArray(value)) {
    value.forEach((item) => out.push(...collectMediaRefs(item, seen)));
    return out;
  }
  if (typeof value.media === "number" && !seen.has(value.media)) {
    seen.add(value.media);
    out.push({
      media: value.media,
      type: String(value.type || ""),
      bytes: Number(value.bytes) || 0,
    });
  }
  Object.values(value).forEach((item) => {
    if (item && typeof item === "object") {
      out.push(...collectMediaRefs(item, seen));
    }
  });
  return out;
}

function findEmailPayload(value) {
  if (!value || typeof value !== "object") return null;
  if (Array.isArray(value)) {
    for (const item of value) {
      const found = findEmailPayload(item);
      if (found) return found;
    }
    return null;
  }
  const hasSubjectOrFrom = "subject" in value || "from" in value || "sender" in value;
  const hasBody = "body" in value || "text" in value || "snippet" in value || "html" in value;
  if (hasSubjectOrFrom && hasBody) return value;
  for (const child of Object.values(value)) {
    if (child && typeof child === "object") {
      const found = findEmailPayload(child);
      if (found) return found;
    }
  }
  return null;
}

function flattenSpans(span, depth = 0, path = "0", out = []) {
  if (!span) return out;
  out.push({ span, depth, path });
  (span.children || []).forEach((child, idx) => {
    flattenSpans(child, depth + 1, `${path}.${idx}`, out);
  });
  return out;
}

function formatUtc(value) {
  if (!value) return "";
  return String(value).replace("T", " ").replace("Z", "").slice(0, 19);
}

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

function isMediaRef(value) {
  return Boolean(value && typeof value === "object" && typeof value.media === "number" && value.type);
}

function messagesOf(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  if (Array.isArray(value.messages) && value.messages.every((m) => m && typeof m === "object" && m.role)) {
    return value.messages;
  }
  if (Array.isArray(value.choices) && value.choices.length) {
    return value.choices.map((c) => ({ role: "assistant", ...(c?.message || {}) }));
  }
  const hasInstructions = value.instructions !== undefined;
  const isMsgArray =
    Array.isArray(value.input) &&
    value.input.length > 0 &&
    value.input.every((m) => m && typeof m === "object" && (m.role || m.type));
  if (hasInstructions || isMsgArray) {
    const input = Array.isArray(value.input)
      ? value.input.map((m) => (m && typeof m === "object" && (m.role || m.type) ? m : { role: "user", content: m }))
      : value.input !== undefined
        ? [{ role: "user", content: value.input }]
        : [];
    return [...(value.instructions ? [{ role: "system", content: value.instructions }] : []), ...input];
  }
  if (
    Array.isArray(value.output) &&
    value.output.length > 0 &&
    value.output.every((item) => item && typeof item === "object" && item.type)
  ) {
    return value.output;
  }
  return null;
}

const ROLE_TONE = {
  system: "neutral",
  user: "brand",
  assistant: "positive",
  tool: "warning",
  function_call: "warning",
  function_call_output: "neutral",
};

const SETTING_KEYS = ["model", "reasoning_effort", "temperature", "store", "timeout"];

function ReadableMessage({ message }) {
  const kind = message.role || message.type || "message";
  if (message.type === "reasoning") return null;
  let body = message.content;
  let title = kind;
  if (message.type === "function_call") {
    title = `tool call · ${message.name}`;
    body = parsedJson(message.arguments) ?? message.arguments;
  } else if (message.type === "function_call_output") {
    title = "tool result";
    body = parsedJson(message.output) ?? message.output;
  } else if (Array.isArray(body)) {
    body = body
      .map((part) => {
        if (typeof part === "string") return part;
        if (part?.type === "image_url" || part?.type === "input_image") return "[image]";
        return part?.text ?? JSON.stringify(part);
      })
      .join("\n");
  }
  const calls = message.tool_calls || [];
  const badge = <Badge tone={ROLE_TONE[message.type] || ROLE_TONE[kind] || "neutral"}>{title}</Badge>;
  const hasBody = body !== null && body !== undefined && body !== "";
  if (kind === "system" && typeof body === "string" && body.length > 300) {
    return (
      <details className="rounded-control border border-rule bg-raised p-3" dir="ltr">
        <summary className="cursor-pointer flex items-center gap-2 min-w-0">
          {badge}
          <span className="text-xs text-muted truncate" dir="auto">
            {body.slice(0, 120)}
          </span>
        </summary>
        <div className="mt-2">
          <ReadableValue value={body} depth={1} />
        </div>
      </details>
    );
  }
  return (
    <div className="rounded-control border border-rule bg-raised p-3 space-y-2" dir="ltr">
      <div>{badge}</div>
      {hasBody && <ReadableValue value={body} depth={1} />}
      {calls.map((call, idx) => (
        <div key={call.id || idx} className="space-y-1">
          <Badge tone="warning">tool call · {call.function?.name || call.name || "tool"}</Badge>
          <ReadableValue value={parsedJson(call.function?.arguments) ?? call.function?.arguments} depth={1} />
        </div>
      ))}
    </div>
  );
}

function ReadableValue({ value, depth = 0 }) {
  if (depth > 10) {
    return <pre className="text-xs whitespace-pre-wrap break-words num text-ink">{JSON.stringify(value, null, 2)}</pre>;
  }
  const asJson = parsedJson(value);
  if (asJson !== null) return <ReadableValue value={asJson} depth={depth + 1} />;
  if (value === null || value === undefined || value === "") return <span className="text-xs text-faint">—</span>;
  if (typeof value !== "object") {
    return (
      <div className="whitespace-pre-wrap break-words text-[13px] text-ink leading-relaxed" dir="auto" style={{ unicodeBidi: "plaintext" }}>
        {String(value)}
      </div>
    );
  }
  if (isMediaRef(value)) {
    return (
      <span className="text-xs text-muted num" dir="ltr">
        [{value.type} · {value.bytes ?? 0} bytes]
      </span>
    );
  }

  const messages = depth <= 1 ? messagesOf(value) : null;
  if (messages) {
    const settings = SETTING_KEYS.filter((key) => value[key] !== undefined && typeof value[key] !== "object");
    const tools = (value.tools || []).map((tool) => tool?.name || tool?.function?.name).filter(Boolean);
    const usage =
      value.usage && typeof value.usage === "object"
        ? Object.entries(value.usage).filter(([, n]) => typeof n === "number")
        : [];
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
          <ReadableMessage key={index} message={message} />
        ))}
      </div>
    );
  }

  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-xs text-faint">—</span>;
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
            <ReadableValue value={item} depth={depth + 1} />
          </li>
        ))}
      </ol>
    );
  }

  const entries = Object.entries(value);
  if (entries.length === 0) return <span className="text-xs text-faint">—</span>;
  return (
    <dl className="grid grid-cols-[minmax(6rem,auto)_minmax(0,1fr)] gap-x-4 gap-y-1.5">
      {entries.map(([key, item]) => (
        <div key={key} className="contents">
          <dt className="text-xs text-muted num pt-0.5" dir="ltr">
            {key}
          </dt>
          <dd className="min-w-0">
            <ReadableValue value={item} depth={depth + 1} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function SpanPayload({ value, readable }) {
  if (!readable) {
    return (
      <pre
        className="text-xs bg-ground border border-border rounded-control p-3 overflow-auto whitespace-pre-wrap break-words num text-ink max-h-[32rem]"
        dir="ltr"
      >
        {value === undefined ? "null" : JSON.stringify(value, null, 2)}
      </pre>
    );
  }
  return (
    <div className="bg-ground border border-border rounded-control p-3 overflow-auto max-h-[32rem]" dir="ltr">
      <ReadableValue value={value} />
    </div>
  );
}

export function TracesScreen({ initialTraceId = "", onClearInitialTrace }) {
  const { t } = useLanguage();
  const [subTab, setSubTab] = useState("list");
  const [q, setQ] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [flag, setFlag] = useState("");
  const [fromDay, setFromDay] = useState("");
  const [toDay, setToDay] = useState("");

  const [items, setItems] = useState([]);
  const [nextCursor, setNextCursor] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");

  const [selectedId, setSelectedId] = useState(initialTraceId || "");
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [selectedSpanPath, setSelectedSpanPath] = useState("0");
  const [spanViewMode, setSpanViewMode] = useState("graph");
  const [readable, setReadable] = useState(true);

  const [flagOpen, setFlagOpen] = useState(false);
  const [flagNote, setFlagNote] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const [evalSheetOpen, setEvalSheetOpen] = useState(false);
  const [evalText, setEvalText] = useState("");
  const [evalIntent, setEvalIntent] = useState("add");
  const [evalKind, setEvalKind] = useState("");
  const [evalAmounts, setEvalAmounts] = useState("");
  const [evalOffset, setEvalOffset] = useState("0");

  const [casesOpen, setCasesOpen] = useState(false);
  const [cases, setCases] = useState([]);
  const [casesLoading, setCasesLoading] = useState(false);

  const buildQuery = useCallback(
    (after = "") => {
      const p = new URLSearchParams();
      if (q.trim()) p.set("q", q.trim());
      if (source) p.set("source", source);
      if (status) p.set("status", status);
      if (flag) p.set("flag", flag);
      if (fromDay) p.set("from", fromDay);
      if (toDay) p.set("to", toDay);
      if (after) p.set("after", after);
      const qs = p.toString();
      return qs ? `traces?${qs}` : "traces";
    },
    [q, source, status, flag, fromDay, toDay]
  );

  const loadList = useCallback(
    async (after = "", append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      setError("");
      try {
        const res = await api(buildQuery(after));
        const rows = res.traces || [];
        setItems((prev) => (append ? [...prev, ...rows] : rows));
        setNextCursor(res.next || "");
      } catch (err) {
        setError(err.message || t.loadFailed);
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [buildQuery, t.loadFailed]
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      loadList("", false);
    }, 180);
    return () => clearTimeout(timer);
  }, [loadList]);

  const openDetail = useCallback(async (id) => {
    if (!id) return;
    setSelectedId(id);
    setSubTab("list");
    setDetailLoading(true);
    setDetailError("");
    setConfirmDelete(false);
    setFlagOpen(false);
    setFlagNote("");
    try {
      const res = await api(`traces/${id}`);
      setDetail(res);
      setSelectedSpanPath("0");
    } catch (err) {
      setDetailError(err.message || t.loadFailed);
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    if (initialTraceId) {
      openDetail(initialTraceId);
      onClearInitialTrace?.();
    }
  }, [initialTraceId, onClearInitialTrace, openDetail]);

  const loadCases = async () => {
    setCasesLoading(true);
    try {
      const res = await api("evalcases");
      setCases(res.cases || []);
    } catch (err) {
      toast.error(err.message || t.loadFailed);
    } finally {
      setCasesLoading(false);
    }
  };

  const openCasesSheet = () => {
    setCasesOpen(true);
    loadCases();
  };

  const handleDeleteCase = async (caseId) => {
    setBusyAction(`del-case-${caseId}`);
    try {
      await api(`evalcases/${caseId}`, { method: "DELETE" });
      setCases((prev) => prev.filter((c) => c.id !== caseId));
    } catch (err) {
      toast.error(err.message || t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const flatSpans = useMemo(
    () => (detail?.root ? flattenSpans(detail.root) : []),
    [detail]
  );

  const graphSpan = useMemo(
    () => flatSpans.find((s) => s.span?.kind === "graph" && s.span?.fields?.graph)?.span || null,
    [flatSpans],
  );

  const activeSpanEntry = useMemo(
    () => flatSpans.find((s) => s.path === selectedSpanPath) || flatSpans[0] || null,
    [flatSpans, selectedSpanPath]
  );

  const activeMediaRefs = useMemo(() => {
    if (!activeSpanEntry?.span) return [];
    return collectMediaRefs([activeSpanEntry.span.input, activeSpanEntry.span.output]);
  }, [activeSpanEntry]);

  const activeEmail = useMemo(() => {
    if (!activeSpanEntry?.span) return null;
    return (
      findEmailPayload(activeSpanEntry.span.input) ||
      findEmailPayload(activeSpanEntry.span.output)
    );
  }, [activeSpanEntry]);

  const handleFlagSubmit = async (e) => {
    e.preventDefault();
    if (!detail?.trace?.id) return;
    setBusyAction("flag");
    try {
      await api(`traces/${detail.trace.id}/flag`, {
        method: "POST",
        body: { note: flagNote.trim() },
      });
      setFlagOpen(false);
      await openDetail(detail.trace.id);
      loadList("", false);
    } catch (err) {
      toast.error(err.message || t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const handleClearFlag = async () => {
    if (!detail?.trace?.id) return;
    setBusyAction("clearFlag");
    try {
      await api(`traces/${detail.trace.id}/flag`, { method: "DELETE" });
      await openDetail(detail.trace.id);
      loadList("", false);
    } catch (err) {
      toast.error(err.message || t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const openSaveEval = () => {
    const tr = detail?.trace;
    if (!tr) return;
    setEvalText(tr.text || "");
    setEvalIntent("add");
    setEvalKind("");
    setEvalAmounts("");
    setEvalOffset("0");
    setEvalSheetOpen(true);
  };

  const handleSaveEval = async (e) => {
    e.preventDefault();
    if (!detail?.trace?.id || !evalText.trim()) return;
    const parsedAmounts = evalAmounts
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n > 0);
    setBusyAction("eval");
    try {
      await api(`traces/${detail.trace.id}/eval`, {
        method: "POST",
        body: {
          text: evalText.trim(),
          intent: evalIntent,
          kind: evalKind || undefined,
          amounts: parsedAmounts,
          date_offset_days: Number(evalOffset) || 0,
        },
      });
      setEvalSheetOpen(false);
      await openDetail(detail.trace.id);
      loadList("", false);
    } catch (err) {
      toast.error(err.message || t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const handleDeleteTrace = async () => {
    if (!detail?.trace?.id) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    setBusyAction("delete");
    try {
      const removedId = detail.trace.id;
      await api(`traces/${removedId}`, { method: "DELETE" });
      setSelectedId("");
      setDetail(null);
      setItems((prev) => prev.filter((item) => item.id !== removedId));
    } catch (err) {
      toast.error(err.message || t.loadFailed);
    } finally {
      setBusyAction("");
      setConfirmDelete(false);
    }
  };

  const hasFilters = Boolean(q || source || status || flag || fromDay || toDay);

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.traces}
        subtitle={t.navDesc.traces}
        actions={
          <Button size="sm" variant="secondary" onClick={openCasesSheet}>
            {t.tracesUi.flags.eval}
          </Button>
        }
      />

      <UnderlineTabs
        value={subTab}
        onChange={(v) => {
          setSubTab(v);
          if (v === "dashboards") setSelectedId("");
        }}
        items={[
          { value: "list", label: t.tracesUi.dash.tabs.list },
          { value: "dashboards", label: t.tracesUi.dash.tabs.dashboards },
        ]}
      />

      {subTab === "dashboards" ? (
        <TraceDashboards />
      ) : selectedId ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setSelectedId("");
                setDetail(null);
                setConfirmDelete(false);
              }}
            >
              {t.tracesUi.back}
            </Button>

            {detail?.trace && (
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" variant="secondary" onClick={() => setFlagOpen((v) => !v)}>
                  {t.tracesUi.flagIt}
                </Button>
                {(detail.trace.flags || []).length > 0 && (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busyAction === "clearFlag"}
                    onClick={handleClearFlag}
                  >
                    {t.tracesUi.clearFlag}
                  </Button>
                )}
                <Button size="sm" variant="secondary" onClick={openSaveEval}>
                  {t.tracesUi.saveCase}
                </Button>
                <Button
                  size="sm"
                  variant={confirmDelete ? "danger" : "ghost"}
                  disabled={busyAction === "delete"}
                  onClick={handleDeleteTrace}
                >
                  {confirmDelete ? t.confirmDelete : t.delete}
                </Button>
              </div>
            )}
          </div>

          {detailLoading ? (
            <Panel>
              <SkeletonRows rows={5} />
            </Panel>
          ) : detailError ? (
            <ErrorBlock message={detailError} onRetry={() => openDetail(selectedId)} />
          ) : detail?.trace ? (
            <>
              {flagOpen && (
                <Panel>
                  <form onSubmit={handleFlagSubmit} className="flex flex-wrap items-end gap-3">
                    <Field label={t.tracesUi.flagIt} className="flex-1 min-w-[240px]">
                      <Input
                        value={flagNote}
                        onChange={(e) => setFlagNote(e.target.value)}
                        placeholder={t.tracesUi.notePlaceholder}
                      />
                    </Field>
                    <div className="flex items-center gap-2">
                      <Button type="button" size="sm" variant="ghost" onClick={() => setFlagOpen(false)}>
                        {t.cancel}
                      </Button>
                      <Button type="submit" size="sm" variant="primary" disabled={busyAction === "flag"}>
                        {t.save}
                      </Button>
                    </div>
                  </form>
                </Panel>
              )}

              <Panel>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="neutral">{detail.trace.source}</Badge>
                      <Badge tone={statusTone(detail.trace.status)}>
                        {t.tracesUi.status[detail.trace.status] || detail.trace.status}
                      </Badge>
                      {(detail.trace.flags || []).map((f) => (
                        <Badge key={f} tone={flagTone(f)}>
                          {t.tracesUi.flags[f] || f}
                        </Badge>
                      ))}
                      <span className="text-xs text-faint num" dir="ltr">
                        {detail.trace.id}
                      </span>
                    </div>
                    <h2 className="text-base font-semibold text-ink break-words" dir="auto">
                      {detail.trace.name || detail.trace.label || detail.trace.id}
                    </h2>
                    {detail.trace.text && (
                      <p className="text-sm text-muted whitespace-pre-wrap break-words" dir="auto">
                        {detail.trace.text}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-4 text-xs text-muted num shrink-0" dir="ltr">
                    <span>{formatUtc(detail.trace.created_utc)}</span>
                    <span>{formatNumber(detail.trace.ms)} ms</span>
                    <span>${Number(detail.trace.usd || 0).toFixed(4)}</span>
                    {detail.trace.media > 0 && <span>media: {detail.trace.media}</span>}
                  </div>
                </div>

                {detail.trace.note && (
                  <div className="mt-3 rounded-control bg-negative-soft/60 border border-negative/25 px-3 py-2 text-xs text-negative-ink whitespace-pre-wrap break-words" dir="auto">
                    {detail.trace.note}
                  </div>
                )}

                {detail.trace.status === "outsider" && (
                  <div className="mt-3 rounded-control bg-warning-soft/70 px-3 py-2.5 text-sm text-warning-ink">
                    {t.tracesUi.outsider}{" "}
                    {detail.trace.reason && <span className="num font-medium" dir="ltr">({detail.trace.reason})</span>}
                  </div>
                )}

                {(detail.trace.corrections || []).length > 0 && (
                  <div className="mt-4 pt-3 border-t border-rule space-y-2">
                    <div className="text-xs font-medium text-muted">{t.tracesUi.corrections}</div>
                    <div className="space-y-1.5">
                      {detail.trace.corrections.map((c, idx) => (
                        <div key={idx} className="text-xs bg-ground rounded-control px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                          <span className="text-ink" dir="auto">
                            {c.action === "delete"
                              ? t.tracesUi.removed
                              : c.action === "undo_run"
                              ? t.tracesUi.runUndone
                              : t.tracesUi.edited}
                            {c.note ? ` — ${c.note}` : ""}
                          </span>
                          {c.trace && (
                            <button
                              type="button"
                              onClick={() => openDetail(c.trace)}
                              className="text-brand-ink hover:underline num"
                              dir="ltr"
                            >
                              {t.tracesUi.byTrace}: {c.trace}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </Panel>

              {detail.root && (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
                  {/* Span Tree or LangGraph Graph View */}
                  <Panel className="lg:col-span-5" padding="p-3">
                    <PanelHeader
                      title={`${flatSpans.length} ${t.tracesUi.steps}`}
                      action={
                        graphSpan && (
                          <Segmented
                            value={spanViewMode}
                            onChange={setSpanViewMode}
                            items={[
                              { value: "graph", label: t.tracesUi.graphView },
                              { value: "timeline", label: t.tracesUi.timelineView },
                            ]}
                          />
                        )
                      }
                      className="px-2 mb-2"
                    />
                    {graphSpan && spanViewMode === "graph" ? (
                      <Suspense fallback={<SkeletonRows rows={4} />}>
                        <TraceGraphView
                          graphSpan={graphSpan}
                          flatSpans={flatSpans}
                          selectedPath={activeSpanEntry?.path || ""}
                          onSelectSpanPath={setSelectedSpanPath}
                        />
                      </Suspense>
                    ) : (
                      <div className="space-y-1">
                        {flatSpans.map(({ span, depth, path }) => {
                          const active = path === activeSpanEntry?.path;
                          return (
                            <button
                              key={path}
                              type="button"
                              onClick={() => setSelectedSpanPath(path)}
                              className={clsx(
                                "w-full text-start px-2.5 py-2 rounded-control border transition-colors pressable flex items-center justify-between gap-2",
                                active
                                  ? "bg-raised border-border text-ink"
                                  : "bg-transparent border-transparent hover:bg-raised/60 text-muted"
                              )}
                              style={{ paddingInlineStart: `${10 + depth * 14}px` }}
                            >
                              <div className="min-w-0 flex items-center gap-2">
                                <span
                                  className={clsx(
                                    "w-1.5 h-1.5 rounded-full shrink-0",
                                    span.error ? "bg-negative" : span.kind === "write" ? "bg-positive" : "bg-brand"
                                  )}
                                />
                                <span className="text-xs font-medium text-ink truncate" dir="ltr">
                                  {span.name}
                                </span>
                              </div>
                              <span className="text-[11px] text-faint num shrink-0" dir="ltr">
                                {span.ms ?? 0}ms
                                {span.fields?.usd ? ` · $${Number(span.fields.usd).toFixed(4)}` : ""}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    )}

                    {(detail.trace.writes || []).length > 0 && (
                      <div className="mt-4 pt-3 border-t border-rule px-2">
                        <div className="text-[11px] font-medium text-faint mb-1.5">Writes</div>
                        <div className="space-y-1 text-xs text-muted num" dir="ltr">
                          {detail.trace.writes.map((w, idx) => (
                            <div key={idx} className="truncate">{w}</div>
                          ))}
                        </div>
                      </div>
                    )}
                  </Panel>

                  {/* Active Span Inspector */}
                  <Panel className="lg:col-span-7">
                    {!activeSpanEntry ? (
                      <EmptyState message={t.tracesUi.pick} />
                    ) : (
                      <div className="space-y-4">
                        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-rule">
                          <div className="min-w-0">
                            <div className="text-sm font-semibold text-ink break-all" dir="ltr">
                              {activeSpanEntry.span.name}
                            </div>
                            <div className="text-xs text-faint num mt-0.5 flex flex-wrap gap-3" dir="ltr">
                              <span>kind: {activeSpanEntry.span.kind}</span>
                              <span>start: +{activeSpanEntry.span.start_ms ?? 0}ms</span>
                              <span>dur: {activeSpanEntry.span.ms ?? 0}ms</span>
                              {activeSpanEntry.span.error && (
                                <span className="text-negative">error: {activeSpanEntry.span.error}</span>
                              )}
                            </div>
                          </div>
                          <Segmented
                            value={readable ? "readable" : "json"}
                            onChange={(v) => setReadable(v === "readable")}
                            items={[
                              { value: "readable", label: t.tracesUi.readable },
                              { value: "json", label: "JSON" },
                            ]}
                          />
                        </div>

                        {activeMediaRefs.length > 0 && (
                          <div className="space-y-2">
                            {activeMediaRefs.map((ref) => {
                              const url = `/api/traces/${detail.trace.id}/media/${ref.media}`;
                              if (ref.type.startsWith("audio/")) {
                                return (
                                  <div key={ref.media} className="bg-ground border border-border rounded-control p-2.5">
                                    <audio controls src={url} className="w-full h-9" />
                                  </div>
                                );
                              }
                              if (ref.type.startsWith("image/")) {
                                return (
                                  <div key={ref.media} className="bg-ground border border-border rounded-control p-2">
                                    <img
                                      src={url}
                                      alt=""
                                      className="max-h-72 w-auto rounded-control object-contain"
                                    />
                                  </div>
                                );
                              }
                              return (
                                <a
                                  key={ref.media}
                                  href={url}
                                  className="inline-block text-xs text-brand-ink hover:underline num"
                                  dir="ltr"
                                >
                                  media #{ref.media} ({ref.type || "file"}, {ref.bytes} bytes)
                                </a>
                              );
                            })}
                          </div>
                        )}

                        {readable && activeEmail && (
                          <div className="rounded-control border border-border bg-ground p-3 space-y-1.5">
                            <div className="text-[11px] font-medium text-faint">{t.tracesUi.email}</div>
                            {(activeEmail.from || activeEmail.sender) && (
                              <div className="text-xs text-muted" dir="auto">
                                {activeEmail.from || activeEmail.sender}
                              </div>
                            )}
                            {activeEmail.subject && (
                              <div className="text-sm font-semibold text-ink" dir="auto">
                                {activeEmail.subject}
                              </div>
                            )}
                            <pre className="text-xs text-ink whitespace-pre-wrap break-words font-sans leading-relaxed" dir="auto">
                              {String(activeEmail.body || activeEmail.text || activeEmail.snippet || "")}
                            </pre>
                          </div>
                        )}

                        {activeSpanEntry.span.fields &&
                          Object.keys(activeSpanEntry.span.fields).length > 0 && (
                            <div className="space-y-1">
                              <div className="text-xs font-medium text-muted">{t.tracesUi.fields}</div>
                              <SpanPayload value={activeSpanEntry.span.fields} readable={readable} />
                            </div>
                          )}

                        <div className="space-y-1">
                          <div className="text-xs font-medium text-muted">{t.tracesUi.input}</div>
                          <SpanPayload value={activeSpanEntry.span.input} readable={readable} />
                        </div>

                        <div className="space-y-1">
                          <div className="text-xs font-medium text-muted">{t.tracesUi.output}</div>
                          <SpanPayload value={activeSpanEntry.span.output} readable={readable} />
                        </div>
                      </div>
                    )}
                  </Panel>
                </div>
              )}
            </>
          ) : null}
        </div>
      ) : (
        <>
          <Panel padding="p-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
              <div className="lg:col-span-2">
                <Input
                  compact
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder={t.tracesUi.search}
                />
              </div>
              <Select compact value={source} onChange={(e) => setSource(e.target.value)}>
                <option value="">{t.tracesUi.source}</option>
                {TRACE_SOURCES.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </Select>
              <Select compact value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">{t.tracesUi.statusLabel}</option>
                {TRACE_STATUSES.map((s) => (
                  <option key={s} value={s}>{t.tracesUi.status[s] || s}</option>
                ))}
              </Select>
              <Select compact value={flag} onChange={(e) => setFlag(e.target.value)}>
                <option value="">{t.tracesUi.anyFlag}</option>
                {TRACE_FLAGS.map((f) => (
                  <option key={f} value={f}>{t.tracesUi.flags[f] || f}</option>
                ))}
              </Select>
              <div className="flex items-center gap-2">
                <Input
                  compact
                  type="date"
                  value={fromDay}
                  onChange={(e) => setFromDay(e.target.value)}
                  aria-label={t.tracesUi.from}
                />
                {hasFilters && (
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => {
                      setQ("");
                      setSource("");
                      setStatus("");
                      setFlag("");
                      setFromDay("");
                      setToDay("");
                    }}
                  >
                    {t.tracesUi.clearFilters}
                  </Button>
                )}
              </div>
            </div>
          </Panel>

          <Panel>
            {loading ? (
              <SkeletonRows rows={6} />
            ) : error ? (
              <ErrorBlock message={error} onRetry={() => loadList("", false)} />
            ) : items.length === 0 ? (
              <EmptyState message={hasFilters ? t.tracesUi.noMatch : t.tracesUi.none} />
            ) : (
              <div className="divide-y divide-rule">
                {items.map((item) => {
                  const titleText = item.name || item.label || item.id;
                  const snippet = item.text || item.summary || "";
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => openDetail(item.id)}
                      className="w-full py-3 first:pt-1 last:pb-1 text-start flex flex-wrap items-center justify-between gap-3 hover:bg-raised/60 px-2 -mx-2 rounded-control transition-colors"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone="neutral">{item.source}</Badge>
                          <Badge tone={statusTone(item.status)}>
                            {t.tracesUi.status[item.status] || item.status}
                          </Badge>
                          {(item.flags || []).map((f) => (
                            <Badge key={f} tone={flagTone(f)}>
                              {t.tracesUi.flags[f] || f}
                            </Badge>
                          ))}
                          <span className="text-sm font-medium text-ink truncate" dir="auto">
                            {titleText}
                          </span>
                        </div>
                        {snippet && (
                          <div className="text-xs text-muted truncate max-w-3xl" dir="auto">
                            {snippet}
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-3 text-xs text-faint num shrink-0" dir="ltr">
                        <span>{formatNumber(item.ms || 0)}ms</span>
                        {item.usd > 0 && <span>${Number(item.usd).toFixed(4)}</span>}
                        <span className="hidden sm:inline">{formatUtc(item.created_utc)}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {nextCursor && (
              <div className="mt-4 pt-3 border-t border-rule flex justify-center">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={loadingMore}
                  onClick={() => loadList(nextCursor, true)}
                >
                  {loadingMore ? t.loading : t.tracesUi.more}
                </Button>
              </div>
            )}
          </Panel>
        </>
      )}

      {/* Save Eval Case Sheet */}
      <Sheet
        open={evalSheetOpen}
        onClose={() => setEvalSheetOpen(false)}
        title={t.tracesUi.saveCase}
        subtitle={t.tracesUi.withAudio}
      >
        <form onSubmit={handleSaveEval} className="space-y-4">
          <Field label={t.tracesUi.caseText}>
            <Input
              required
              value={evalText}
              onChange={(e) => setEvalText(e.target.value)}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t.tracesUi.caseIntent}>
              <Select value={evalIntent} onChange={(e) => setEvalIntent(e.target.value)}>
                {EVAL_INTENTS.map((i) => (
                  <option key={i} value={i}>{i}</option>
                ))}
              </Select>
            </Field>
            <Field label={t.tracesUi.caseKind}>
              <Select value={evalKind} onChange={(e) => setEvalKind(e.target.value)}>
                <option value="">—</option>
                {FORM_KINDS.map((k) => (
                  <option key={k} value={k}>{t.kinds[k] || k}</option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t.tracesUi.caseAmounts}>
              <Input
                dir="ltr"
                value={evalAmounts}
                onChange={(e) => setEvalAmounts(e.target.value)}
                placeholder="140, 25"
              />
            </Field>
            <Field label={t.tracesUi.caseOffset}>
              <Input
                dir="ltr"
                type="number"
                min="-7"
                max="0"
                value={evalOffset}
                onChange={(e) => setEvalOffset(e.target.value)}
              />
            </Field>
          </div>
          <p className="text-xs text-muted">{t.tracesUi.caseHint}</p>
          <div className="flex items-center justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setEvalSheetOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" variant="primary" disabled={busyAction === "eval"}>
              {t.save}
            </Button>
          </div>
        </form>
      </Sheet>

      {/* Saved Eval Cases Sheet */}
      <Sheet
        open={casesOpen}
        onClose={() => setCasesOpen(false)}
        title={t.tracesUi.flags.eval}
        subtitle={t.tracesUi.caseHint}
        size="lg"
      >
        {casesLoading ? (
          <SkeletonRows rows={4} />
        ) : cases.length === 0 ? (
          <EmptyState message={t.noData} />
        ) : (
          <div className="divide-y divide-rule">
            {cases.map((c) => (
              <div key={c.id} className="py-3 first:pt-0 last:pb-0 space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1 min-w-0">
                    <div className="text-sm font-medium text-ink" dir="auto">
                      {c.text}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-muted num" dir="ltr">
                      <Badge tone="brand">{c.intent}</Badge>
                      {c.kind && <Badge tone="neutral">{c.kind}</Badge>}
                      {(c.amounts || []).length > 0 && <span>[{c.amounts.join(", ")}]</span>}
                      {c.date_offset_days ? <span>offset: {c.date_offset_days}d</span> : null}
                    </div>
                  </div>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={busyAction === `del-case-${c.id}`}
                    onClick={() => handleDeleteCase(c.id)}
                  >
                    {t.delete}
                  </Button>
                </div>
                {c.audio && (
                  <audio controls src={`/api/evalcases/${c.id}/audio`} className="w-full h-8" />
                )}
              </div>
            ))}
          </div>
        )}
      </Sheet>
    </div>
  );
}
