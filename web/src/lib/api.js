import { getDataMode, mockApiResponse } from "./fixtures.js";
import { shortId } from "./money.js";

export function notifyDataChanged() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("falousi:data-changed"));
  }
}

export function onDataChanged(handler) {
  if (typeof window === "undefined") return () => {};
  window.addEventListener("falousi:data-changed", handler);
  return () => window.removeEventListener("falousi:data-changed", handler);
}

export function openTrace(id) {
  if (typeof window === "undefined" || !id) return;
  window.dispatchEvent(new CustomEvent("falousi:open-trace", { detail: id }));
}

function handleUnauthorized(status) {
  if (status === 401 && typeof window !== "undefined") {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
}

export async function api(path, options = {}) {
  const endpoint = String(path || "").replace(/^\/?(?:api\/)?/, "");
  const mode = getDataMode();
  if (mode) {
    const res = mockApiResponse(mode, endpoint, options);
    if (options.method && options.method !== "GET" && endpoint !== "translate") {
      notifyDataChanged();
    }
    return res;
  }

  const response = await fetch(`/api/${endpoint}`, {
    method: options.method || "GET",
    headers: options.body ? { "Content-Type": "application/json" } : {},
    body: options.body ? JSON.stringify(options.body) : undefined,
  });

  handleUnauthorized(response.status);
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(err.error || "failed");
  }

  const result = await response.json();
  if (options.method && options.method !== "GET" && endpoint !== "translate") {
    notifyDataChanged();
  }
  return result;
}

export async function sendAudio(blob, seconds) {
  const lang = typeof localStorage !== "undefined" ? localStorage.getItem("falousi.lang") || "ar" : "ar";
  const mode = getDataMode();
  if (mode) {
    const out = {
      reply: lang === "en" ? "Voice note processed in preview mode." : "تم تسجيل الصوت في وضع المعاينة.",
      heard: lang === "en" ? "50 coffee" : "50 قهوة",
    };
    notifyDataChanged();
    return out;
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

  handleUnauthorized(response.status);
  if (!response.ok) throw new Error("audio");
  const result = await response.json();
  notifyDataChanged();
  return result;
}

export async function sendImage(file) {
  const lang = typeof localStorage !== "undefined" ? localStorage.getItem("falousi.lang") || "ar" : "ar";
  const mode = getDataMode();
  if (mode) {
    const out = {
      reply: lang === "en" ? "Screenshot parsed in preview mode." : "تم قراءة الصورة في وضع المعاينة.",
    };
    notifyDataChanged();
    return out;
  }

  const response = await fetch("/api/screenshot", {
    method: "POST",
    headers: {
      "Content-Type": file.type || "image/jpeg",
      "X-Message-Id": shortId(),
    },
    body: file,
  });

  handleUnauthorized(response.status);
  if (!response.ok) throw new Error("image");
  const result = await response.json();
  notifyDataChanged();
  return result;
}

export async function uploadImport(file, mapping) {
  if (getDataMode()) throw new Error("demo");
  const query = mapping ? `?mapping=${encodeURIComponent(JSON.stringify(mapping))}` : "";
  const response = await fetch(`/api/import/file${query}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });

  handleUnauthorized(response.status);
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(err.error || "failed");
  }
  return response.json();
}
