import { adapt } from "./adapt.js";
import { getDataMode, mockApiResponse } from "./worstData.js";

export function notifyDataChanged() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("falousi:data-changed"));
  }
}

export function openTrace(id) {
  window.dispatchEvent(new CustomEvent("falousi:open-trace", { detail: id }));
}

export async function api(path, options = {}) {
  const mode = getDataMode();
  if (mode) {
    return mockApiResponse(mode, path, options);
  }
  const response = await fetch(`/api/${path}`, {
    method: options.method || "GET",
    headers: options.body ? { "Content-Type": "application/json" } : {},
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(error.error || "failed");
  }
  const result = await response.json();
  if (options.method && options.method !== "GET" && path !== "translate") {
    notifyDataChanged();
  }
  return options.method && options.method !== "GET" ? result : adapt(path, result);
}

export async function sendAudio(blob, seconds) {
  const lang = typeof localStorage !== "undefined" ? localStorage.getItem("falousi.lang") || "ar" : "ar";
  const mode = getDataMode();
  if (mode) {
    return lang === "en"
      ? { reply: "Voice note processed in preview mode.", heard: "50 coffee" }
      : { reply: "تم تسجيل الصوت في وضع المعاينة.", heard: "50 قهوة" };
  }
  const response = await fetch("/api/voice", {
    method: "POST",
    headers: {
      "Content-Type": blob.type || "audio/wav",
      "X-Message-Id": shortId(),
      "X-Seconds": String(seconds),
      "X-Lang": lang,
    },
    body: blob,
  });
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
  if (!response.ok) {
    throw new Error("audio");
  }
  const result = await response.json();
  notifyDataChanged();
  return result;
}

export async function sendImage(file) {
  const lang = typeof localStorage !== "undefined" ? localStorage.getItem("falousi.lang") || "ar" : "ar";
  const mode = getDataMode();
  if (mode) {
    return {
      reply: lang === "en" ? "Screenshot parsed in preview mode." : "تم قراءة الصورة في وضع المعاينة.",
    };
  }
  const response = await fetch("/api/screenshot", {
    method: "POST",
    headers: {
      "Content-Type": file.type || "image/jpeg",
      "X-Message-Id": shortId(),
    },
    body: file,
  });
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
  if (!response.ok) {
    throw new Error("image");
  }
  const result = await response.json();
  notifyDataChanged();
  return result;
}

export function egp(pt = 0) {
  const negative = pt < 0;
  const whole = Math.abs(pt) / 100;
  const text = Number.isInteger(whole)
    ? whole.toLocaleString("en-US")
    : whole.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return negative ? `-${text}` : text;
}

export function egpNumber(pt = 0) {
  return (pt || 0) / 100;
}

export function fromEgp(pt = 0) {
  return pt ? String(pt / 100) : "";
}

export function formatNumber(val = 0) {
  const n = Number(val) || 0;
  return Number.isInteger(n)
    ? n.toLocaleString("en-US")
    : n.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** "2026-11-04 · 21:40" (Cairo time it was logged). When it was logged on another day than its date, that day shows too. */
export function entryWhen(entry, loggedLabel) {
  // LRI…PDI keeps each stamp left-to-right inside Arabic text, so 2026-11-04 never shows as 04-11-2026.
  const ltr = (text) => `⁦${text}⁩`;
  if (!entry.logged) return ltr(entry.date);
  const [day, time] = entry.logged.split(" ");
  return day === entry.date ? ltr(`${entry.date} · ${time}`) : `${ltr(entry.date)} · ${loggedLabel} ${ltr(`${day} ${time}`)}`;
}

export function shortId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/** A CSV or .xlsx file sent as raw bytes, so traces keep only its size. With a mapping, the owner's choice is applied. */
export async function uploadImport(file, mapping) {
  if (getDataMode()) throw new Error("demo");
  const query = mapping ? `?mapping=${encodeURIComponent(JSON.stringify(mapping))}` : "";
  const response = await fetch(`/api/import/file${query}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(error.error || "failed");
  }
  return response.json();
}
