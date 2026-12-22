// biome-ignore lint/suspicious/noExplicitAny: dynamic trace span JSON payloads
export type TraceAny = any;

export const TRACE_SOURCES = ["telegram", "web", "email", "sms", "job"] as const;
export const TRACE_STATUSES = ["ok", "error", "outsider"] as const;
export const TRACE_FLAGS = ["bad", "corrected", "failed", "unknown", "eval"] as const;
export const EVAL_INTENTS = [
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
] as const;
export const FORM_KINDS = [
  "free",
  "fixed",
  "goal",
  "refund",
  "income",
  "transfer",
  "to_person",
  "from_person",
] as const;

export const SOURCE_COLORS: Record<string, string> = {
  telegram: "var(--chart-1)",
  web: "var(--chart-2)",
  email: "var(--chart-3)",
  sms: "var(--positive)",
  job: "var(--chart-4)",
  outsider: "var(--negative)",
};

export const COST_COLORS = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)"];

const SOURCE_LABELS: Record<"en" | "ar", Record<string, string>> = {
  en: {
    telegram: "telegram",
    web: "web",
    email: "email",
    sms: "sms",
    job: "job",
    outsider: "outsider",
  },
  ar: {
    telegram: "تيليجرام",
    web: "ويب",
    email: "إيميل",
    sms: "رسالة بنك",
    job: "مهمة",
    outsider: "خارجي",
  },
};

export function sourceLabel(source = "", lang = "en"): string {
  const dict = lang === "ar" ? SOURCE_LABELS.ar : SOURCE_LABELS.en;
  return dict[source] || source || "";
}

export function sourceTone(source = ""): string {
  if (source === "sms") return "positive";
  if (source === "email") return "warning";
  if (source === "telegram") return "brand";
  return "neutral";
}

export function statusTone(status = ""): string {
  if (status === "error") return "negative";
  if (status === "outsider") return "warning";
  return "positive";
}

export function flagTone(flag = ""): string {
  if (flag === "bad" || flag === "failed") return "negative";
  if (flag === "unknown") return "warning";
  if (flag === "eval") return "positive";
  if (flag === "corrected") return "brand";
  return "neutral";
}

const EXTRA_TEXT = {
  en: {
    replayBtn: "Replay / Dry-run",
    replaying: "Replaying...",
    replayTitle: "Dry-run replay",
    replayEmpty: "No replayable transaction found in this trace.",
    replayField: "Field",
    replayBefore: "Before",
    replayAfter: "After",
    replayChanged: "Changed",
    replayUnchanged: "No differences detected.",
    replayGraphs: "Replayed graphs",
    replayRetry: "Run replay again",
    parentTrace: "Parent trace",
    childTraces: "Child traces",
    allSpanFlow: "All Span Flow",
    graphMode: "Flow view",
    iteration: "Iteration",
    openChild: "Open child trace",
    skipped: "skipped",
    matched: "matched",
    executed: "executed",
    error: "error",
  },
  ar: {
    replayBtn: "إعادة تشغيل تجريبي",
    replaying: "جاري التشغيل...",
    replayTitle: "نتيجة إعادة التشغيل التجريبي",
    replayEmpty: "لا توجد معاملة قابلة لإعادة التشغيل في هذا التتبع.",
    replayField: "الحقل",
    replayBefore: "قبل",
    replayAfter: "بعد",
    replayChanged: "تغيّر",
    replayUnchanged: "لا توجد اختلافات.",
    replayGraphs: "مخططات إعادة التشغيل",
    replayRetry: "إعادة المحاولة",
    parentTrace: "التتبع الأب",
    childTraces: "التتبعات الفرعية",
    allSpanFlow: "تدفق كل الخطوات",
    graphMode: "عرض المخطط",
    iteration: "التكرار",
    openChild: "فتح التتبع الفرعي",
    skipped: "تم تخطيه",
    matched: "متطابق",
    executed: "تم تنفيذه",
    error: "خطأ",
  },
};

export function traceText(lang = "en") {
  return lang === "ar" ? EXTRA_TEXT.ar : EXTRA_TEXT.en;
}

export function normalizeCorrection(item: TraceAny) {
  const c = item && typeof item === "object" ? item : {};
  const action: string =
    c.action || (c.undone_run ? "undo_run" : c.after === null ? "delete" : "edit");
  const by: string = c.by || c.trace || "";
  const row: string = c.row || c.undone_run || "";
  let detail: string = c.note || "";
  if (
    !detail &&
    c.before &&
    c.after &&
    typeof c.before === "object" &&
    typeof c.after === "object"
  ) {
    const keys = [...new Set([...Object.keys(c.before), ...Object.keys(c.after)])].filter(
      (k) => JSON.stringify(c.before[k]) !== JSON.stringify(c.after[k]),
    );
    if (keys.length) detail = keys.slice(0, 6).join(", ");
  }
  return { action, by, row, detail };
}

const DEFAULT_PRIMARY_STEPS = ["parse", "agent", "speech_to_text", "translate"];
const NON_STEP_KEYS = new Set(["day", "total", "other"]);

export function foldCostRows(rows: TraceAny[] = [], maxPrimary = 4) {
  const totals = new Map<string, number>();
  for (const row of rows) {
    for (const [key, raw] of Object.entries(row || {})) {
      if (NON_STEP_KEYS.has(key)) continue;
      const val = Number(raw) || 0;
      if (val > 0) totals.set(key, (totals.get(key) || 0) + val);
    }
  }
  const ranked = [...totals.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
  const seriesKeys = ranked.length > 0 ? ranked.slice(0, maxPrimary) : DEFAULT_PRIMARY_STEPS;
  const primarySet = new Set(seriesKeys);

  const folded = rows.map((row) => {
    const out: Record<string, TraceAny> = { day: row.day, total: Number(row.total) || 0 };
    for (const key of seriesKeys) out[key] = Number(row[key]) || 0;
    let other = Number(row.other) || 0;
    for (const [key, raw] of Object.entries(row || {})) {
      if (NON_STEP_KEYS.has(key) || primarySet.has(key)) continue;
      other += Number(raw) || 0;
    }
    out.other = Number(other.toFixed(6));
    return out;
  });

  return { rows: folded, seriesKeys };
}

export interface MediaRef {
  media: number;
  type: string;
  bytes: number;
}

export function collectMediaRefs(value: TraceAny, seen = new Set<number>()): MediaRef[] {
  const out: MediaRef[] = [];
  if (!value || typeof value !== "object") return out;
  if (Array.isArray(value)) {
    for (const item of value) out.push(...collectMediaRefs(item, seen));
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
  for (const item of Object.values(value)) {
    if (item && typeof item === "object") out.push(...collectMediaRefs(item, seen));
  }
  return out;
}

export function findEmailPayload(value: TraceAny): Record<string, TraceAny> | null {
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

export interface FlatSpanEntry {
  span: TraceAny;
  depth: number;
  path: string;
}

export function flattenSpans(
  span: TraceAny,
  depth = 0,
  path = "0",
  out: FlatSpanEntry[] = [],
): FlatSpanEntry[] {
  if (!span) return out;
  out.push({ span, depth, path });
  (span.children || []).forEach((child: TraceAny, idx: number) => {
    flattenSpans(child, depth + 1, `${path}.${idx}`, out);
  });
  return out;
}

export function formatUtc(value: unknown): string {
  if (!value) return "";
  return String(value).replace("T", " ").replace("Z", "").slice(0, 19);
}

export function parsedJson(value: unknown): TraceAny | null {
  if (typeof value !== "string") return null;
  const text = value.trim();
  if (!(text.startsWith("{") || text.startsWith("["))) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export function isMediaRef(value: TraceAny): value is MediaRef {
  return Boolean(
    value && typeof value === "object" && typeof value.media === "number" && value.type,
  );
}

export function messagesOf(value: TraceAny): TraceAny[] | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  if (
    Array.isArray(value.messages) &&
    value.messages.every((m: TraceAny) => m && typeof m === "object" && m.role)
  ) {
    return value.messages;
  }
  if (Array.isArray(value.choices) && value.choices.length) {
    return value.choices.map((c: TraceAny) => ({ role: "assistant", ...(c?.message || {}) }));
  }
  const hasInstructions = value.instructions !== undefined;
  const isMsgArray =
    Array.isArray(value.input) &&
    value.input.length > 0 &&
    value.input.every((m: TraceAny) => m && typeof m === "object" && (m.role || m.type));
  if (hasInstructions || isMsgArray) {
    const input = Array.isArray(value.input)
      ? value.input.map((m: TraceAny) =>
          m && typeof m === "object" && (m.role || m.type) ? m : { role: "user", content: m },
        )
      : value.input !== undefined
        ? [{ role: "user", content: value.input }]
        : [];
    return [
      ...(value.instructions ? [{ role: "system", content: value.instructions }] : []),
      ...input,
    ];
  }
  if (
    Array.isArray(value.output) &&
    value.output.length > 0 &&
    value.output.every((item: TraceAny) => item && typeof item === "object" && item.type)
  ) {
    return value.output;
  }
  return null;
}

export const ROLE_TONE: Record<string, string> = {
  system: "neutral",
  user: "brand",
  assistant: "positive",
  tool: "warning",
  function_call: "warning",
  function_call_output: "neutral",
};

export const SETTING_KEYS = ["model", "reasoning_effort", "temperature", "store", "timeout"];
