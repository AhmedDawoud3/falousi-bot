export const TRACE_SOURCES = ["telegram", "web", "email", "job"];
export const TRACE_STATUSES = ["ok", "error", "outsider"];
export const TRACE_FLAGS = ["bad", "corrected", "failed", "unknown", "eval"];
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
];
export const FORM_KINDS = [
  "free",
  "fixed",
  "goal",
  "refund",
  "income",
  "transfer",
  "to_person",
  "from_person",
];

export function statusTone(status) {
  if (status === "error") return "negative";
  if (status === "outsider") return "warning";
  return "positive";
}

export function flagTone(flag) {
  if (flag === "bad" || flag === "failed") return "negative";
  if (flag === "unknown") return "warning";
  if (flag === "eval") return "positive";
  if (flag === "corrected") return "brand";
  return "neutral";
}

export function collectMediaRefs(value, seen = new Set()) {
  const out = [];
  if (!value || typeof value !== "object") return out;
  if (Array.isArray(value)) {
    for (const item of value) {
      out.push(...collectMediaRefs(item, seen));
    }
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

export function findEmailPayload(value) {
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

export function flattenSpans(span, depth = 0, path = "0", out = []) {
  if (!span) return out;
  out.push({ span, depth, path });
  (span.children || []).forEach((child, idx) => {
    flattenSpans(child, depth + 1, `${path}.${idx}`, out);
  });
  return out;
}

export function formatUtc(value) {
  if (!value) return "";
  return String(value).replace("T", " ").replace("Z", "").slice(0, 19);
}

export function parsedJson(value) {
  if (typeof value !== "string") return null;
  const text = value.trim();
  if (!(text.startsWith("{") || text.startsWith("["))) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export function isMediaRef(value) {
  return Boolean(
    value && typeof value === "object" && typeof value.media === "number" && value.type,
  );
}

export function messagesOf(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  if (
    Array.isArray(value.messages) &&
    value.messages.every((m) => m && typeof m === "object" && m.role)
  ) {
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
      ? value.input.map((m) =>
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
    value.output.every((item) => item && typeof item === "object" && item.type)
  ) {
    return value.output;
  }
  return null;
}

export const ROLE_TONE = {
  system: "neutral",
  user: "brand",
  assistant: "positive",
  tool: "warning",
  function_call: "warning",
  function_call_output: "neutral",
};

export const SETTING_KEYS = ["model", "reasoning_effort", "temperature", "store", "timeout"];
