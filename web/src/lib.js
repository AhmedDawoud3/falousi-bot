import { useCallback, useEffect, useState } from "react";

export const fmt = (pt) => (pt / 100).toLocaleString("en-US", { maximumFractionDigits: 2 });
export const egp = (pt) => (pt == null ? "" : pt / 100);
export const newId = () => crypto.randomUUID().replaceAll("-", "").slice(0, 24);

export class ApiError extends Error {}

export async function api(path, { method = "GET", body, headers } = {}) {
  const isFile = body instanceof Blob;
  const response = await fetch(`/api/${path}`, {
    method,
    credentials: "same-origin",
    headers: { ...(body && !isFile ? { "Content-Type": "application/json" } : {}), ...headers },
    body: body == null || isFile ? body : JSON.stringify(body),
  });
  if (response.status === 401) {
    window.dispatchEvent(new Event("signed-out"));
    throw new ApiError("signed-out");
  }
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new ApiError(detail.error || "failed");
  }
  return response.status === 204 ? {} : response.json();
}

export function useData(path) {
  const [state, setState] = useState({ data: null, error: "" });
  const reload = useCallback(async () => {
    try {
      const data = await api(path);
      setState({ data, error: "" });
    } catch (error) {
      setState((current) => ({ ...current, error: error.message }));
    }
  }, [path]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { ...state, reload };
}

export function currentMonth() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit" }).format(new Date());
}

export function shiftMonth(month, offset) {
  const [year, number] = month.split("-").map(Number);
  const index = year * 12 + number - 1 + offset;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
}

export function monthName(month, lang) {
  const [year, number] = month.split("-").map(Number);
  const locale = lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB";
  return new Intl.DateTimeFormat(locale, { month: "long", year: "numeric", timeZone: "UTC" }).format(Date.UTC(year, number - 1, 1));
}

export function shortMonth(month, lang) {
  const [year, number] = month.split("-").map(Number);
  const locale = lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB";
  return new Intl.DateTimeFormat(locale, { month: "short", timeZone: "UTC" }).format(Date.UTC(year, number - 1, 1));
}
