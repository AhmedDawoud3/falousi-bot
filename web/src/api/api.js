import { shortId } from "../ui/money.js";
import { getAuthHeaders, notifyUnauthorized } from "./authToken.js";
import {
  clearApiCache,
  dataChangedMatches,
  fetchCached,
  getCached,
  invalidateForMutation,
  normalizeEndpoint,
  setCached,
  setCacheFetcher,
  subscribeKey,
  useApiQuery,
} from "./cache.js";
import { getDataMode } from "./dataMode.js";

export {
  clearApiCache,
  dataChangedMatches,
  getCached,
  invalidateForMutation,
  setCached,
  subscribeKey,
  useApiQuery,
};

export function notifyDataChanged(endpoint, tags) {
  if (typeof window !== "undefined") {
    const detail = endpoint !== undefined || Array.isArray(tags) ? { endpoint, tags } : undefined;
    window.dispatchEvent(new CustomEvent("falousi:data-changed", { detail }));
  }
}

export function onDataChanged(handler) {
  if (typeof window === "undefined") return () => {};
  window.addEventListener("falousi:data-changed", handler);
  return () => window.removeEventListener("falousi:data-changed", handler);
}

export function emitEntrySaved(entry) {
  if (typeof window !== "undefined" && entry) {
    window.dispatchEvent(new CustomEvent("falousi:entry-saved", { detail: entry }));
  }
}

export function onEntrySaved(handler) {
  if (typeof window === "undefined") return () => {};
  const wrapped = (e) => handler(e.detail);
  window.addEventListener("falousi:entry-saved", wrapped);
  return () => window.removeEventListener("falousi:entry-saved", wrapped);
}

export function emitEntryEnriched(entry) {
  if (typeof window !== "undefined" && entry) {
    window.dispatchEvent(new CustomEvent("falousi:entry-enriched", { detail: entry }));
  }
}

export function onEntryEnriched(handler) {
  if (typeof window === "undefined") return () => {};
  const wrapped = (e) => handler(e.detail);
  window.addEventListener("falousi:entry-enriched", wrapped);
  return () => window.removeEventListener("falousi:entry-enriched", wrapped);
}

export function emitEntryRemoved(id) {
  if (typeof window !== "undefined" && id) {
    window.dispatchEvent(new CustomEvent("falousi:entry-removed", { detail: id }));
  }
}

export function onEntryRemoved(handler) {
  if (typeof window === "undefined") return () => {};
  const wrapped = (e) => handler(e.detail);
  window.addEventListener("falousi:entry-removed", wrapped);
  return () => window.removeEventListener("falousi:entry-removed", wrapped);
}

export function openTrace(id) {
  if (typeof window === "undefined" || !id) return;
  window.dispatchEvent(new CustomEvent("falousi:open-trace", { detail: id }));
}

function handleUnauthorized(status) {
  if (status === 401) {
    clearApiCache();
    notifyUnauthorized(status);
    throw new Error("unauthorized");
  }
}

function isReadOnlyPost(endpoint, options = {}) {
  return (
    endpoint === "translate" ||
    endpoint === "categories/tidy" ||
    endpoint === "categories/command/preview" ||
    endpoint === "catrules/test" ||
    endpoint === "merchants/duplicates" ||
    endpoint === "memories/preview" ||
    endpoint === "memories/test" ||
    (endpoint === "categories/rebuild" && Boolean(options?.body?.dry_run)) ||
    /^entries\/[^/]+\/categorize$/.test(endpoint) ||
    /^entries\/[^/]+\/suggest$/.test(endpoint) ||
    /^traces\/[^/]+\/replay$/.test(endpoint)
  );
}

function isNoInvalidateMutation(endpoint, options = {}) {
  return endpoint === "dashboard/prefs" || isReadOnlyPost(endpoint, options);
}

function emitInvalidation(endpoint) {
  const tags = invalidateForMutation(endpoint);
  if (tags.length > 0) {
    notifyDataChanged(endpoint, tags);
  }
}

async function fetchLiveGet(endpoint, condHeaders) {
  const authHeaders = await getAuthHeaders();
  const response = await fetch(`/api/${endpoint}`, {
    method: "GET",
    headers: {
      ...authHeaders,
      ...condHeaders,
    },
  });
  handleUnauthorized(response.status);
  if (response.status === 304) {
    return { notModified: true };
  }
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(err.error || "failed");
  }
  const etag = response.headers?.get?.("ETag") || response.headers?.get?.("etag") || "";
  const data = await response.json();
  return { data, etag };
}

export async function api(path, options = {}) {
  const endpoint = normalizeEndpoint(path);
  const method = (options.method || "GET").toUpperCase();
  const mode = getDataMode();
  if (mode) {
    if (method === "GET" && !options.noCache) {
      return fetchCached(
        endpoint,
        async () => {
          const { mockApiResponse } = await import("./fixtures.js");
          return { data: mockApiResponse(mode, endpoint, options), etag: "" };
        },
        { force: Boolean(options.force), ttlMs: options.ttlMs },
      );
    }
    const { mockApiResponse } = await import("./fixtures.js");
    const res = mockApiResponse(mode, endpoint, options);
    if (method !== "GET" && !isNoInvalidateMutation(endpoint, options)) {
      emitInvalidation(endpoint);
    }
    return res;
  }

  if (method === "GET" && !options.noCache) {
    return fetchCached(endpoint, (condHeaders) => fetchLiveGet(endpoint, condHeaders), {
      force: Boolean(options.force),
      ttlMs: options.ttlMs,
    });
  }

  const authHeaders = await getAuthHeaders();
  const response = await fetch(`/api/${endpoint}`, {
    method,
    headers: {
      ...authHeaders,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
    body: options.body ? JSON.stringify(options.body) : undefined,
  });

  handleUnauthorized(response.status);
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(err.error || "failed");
  }

  const result = await response.json();
  if (method !== "GET" && !isNoInvalidateMutation(endpoint, options)) {
    emitInvalidation(endpoint);
  }
  return result;
}

export function prefetchApi(path, { ttlMs } = {}) {
  return api(path, { ttlMs }).catch(() => {});
}

setCacheFetcher(api);

export async function sendAudio(blob, seconds, messageId = shortId()) {
  const lang =
    typeof localStorage !== "undefined" ? localStorage.getItem("falousi.lang") || "ar" : "ar";
  const mode = getDataMode();
  if (mode) {
    const out = {
      reply:
        lang === "en" ? "Voice note processed in preview mode." : "تم تسجيل الصوت في وضع المعاينة.",
      heard: lang === "en" ? "50 coffee" : "50 قهوة",
    };
    emitInvalidation("voice");
    return out;
  }

  const authHeaders = await getAuthHeaders();
  const response = await fetch("/api/voice", {
    method: "POST",
    headers: {
      ...authHeaders,
      "Content-Type": blob.type || "audio/wav",
      "X-Message-Id": messageId || shortId(),
      "X-Seconds": String(seconds),
      "X-Lang": lang,
    },
    body: blob,
  });

  handleUnauthorized(response.status);
  if (!response.ok) throw new Error("audio");
  const result = await response.json();
  emitInvalidation("voice");
  return result;
}

const MAX_IMAGE_EDGE = 1600;
const MAX_RAW_IMAGE_BYTES = 900 * 1024;
const WEB_IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

async function decodeImage(file) {
  if (typeof createImageBitmap === "function") {
    try {
      return await createImageBitmap(file);
    } catch {
      // Fallback to <img> element below when ImageBitmap cannot decode the file.
    }
  }
  if (typeof Image === "undefined" || typeof URL === "undefined") return null;
  const url = URL.createObjectURL(file);
  try {
    return await new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = reject;
      img.src = url;
    });
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function prepareImageUpload(file) {
  const fallbackType = file.type?.startsWith("image/") ? file.type : "image/jpeg";
  if (typeof document === "undefined") return { body: file, type: fallbackType };
  let source;
  try {
    source = await decodeImage(file);
  } catch {
    source = null;
  }
  if (!source) return { body: file, type: fallbackType };

  try {
    const w = source.naturalWidth || source.width || 0;
    const h = source.naturalHeight || source.height || 0;
    if (!w || !h) return { body: file, type: fallbackType };

    const longest = Math.max(w, h);
    const scale = longest > MAX_IMAGE_EDGE ? MAX_IMAGE_EDGE / longest : 1;
    const isStandard = WEB_IMAGE_TYPES.has((file.type || "").toLowerCase());
    if (scale === 1 && isStandard && file.size <= MAX_RAW_IMAGE_BYTES) {
      return { body: file, type: file.type };
    }

    const targetW = Math.max(1, Math.round(w * scale));
    const targetH = Math.max(1, Math.round(h * scale));
    const canvas = document.createElement("canvas");
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    if (!ctx) return { body: file, type: fallbackType };
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, targetW, targetH);
    ctx.drawImage(source, 0, 0, targetW, targetH);

    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    if (!blob || (scale === 1 && isStandard && blob.size >= file.size)) {
      return { body: file, type: fallbackType };
    }
    return { body: blob, type: "image/jpeg" };
  } finally {
    if (typeof source?.close === "function") source.close();
  }
}

export async function sendImage(file, messageId = shortId()) {
  const lang =
    typeof localStorage !== "undefined" ? localStorage.getItem("falousi.lang") || "ar" : "ar";
  const mode = getDataMode();
  if (mode) {
    const out = {
      reply:
        lang === "en" ? "Screenshot parsed in preview mode." : "تم قراءة الصورة في وضع المعاينة.",
    };
    emitInvalidation("screenshot");
    return out;
  }

  const prepared = await prepareImageUpload(file);
  const authHeaders = await getAuthHeaders();
  const response = await fetch("/api/screenshot", {
    method: "POST",
    headers: {
      ...authHeaders,
      "Content-Type": prepared.type,
      "X-Message-Id": messageId || shortId(),
    },
    body: prepared.body,
  });

  handleUnauthorized(response.status);
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "imageFailed" }));
    throw new Error(err.error || "imageFailed");
  }
  const result = await response.json();
  emitInvalidation("screenshot");
  return result;
}

export async function uploadImport(file, mapping) {
  if (getDataMode()) throw new Error("demo");
  const query = mapping ? `?mapping=${encodeURIComponent(JSON.stringify(mapping))}` : "";
  const authHeaders = await getAuthHeaders();
  const response = await fetch(`/api/import/file${query}`, {
    method: "POST",
    headers: { ...authHeaders, "Content-Type": "application/octet-stream" },
    body: file,
  });

  handleUnauthorized(response.status);
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(err.error || "failed");
  }
  return response.json();
}

export async function uploadRestore(file) {
  if (getDataMode()) throw new Error("demo");
  const authHeaders = await getAuthHeaders();
  const response = await fetch("/api/restore", {
    method: "POST",
    headers: { ...authHeaders, "Content-Type": "application/octet-stream" },
    body: file,
  });

  handleUnauthorized(response.status);
  if (!response.ok) {
    const err = await response.json().catch(() => ({ error: "failed" }));
    throw new Error(err.error || "failed");
  }
  const result = await response.json();
  emitInvalidation("restore");
  return result;
}
