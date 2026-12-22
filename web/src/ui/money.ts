/**
 * Piaster-first formatting and Cairo time helpers.
 * All monetary figures in Falousi arrive from the backend in integer piasters (`_pt`).
 */

import type { Entry } from "@/types/domain";

export type KindTone = "positive" | "brand" | "warning" | "negative" | "neutral";

export function egp(pt: number | string = 0): string {
  const num = Number(pt) || 0;
  const negative = num < 0;
  const pounds = Math.abs(num) / 100;
  const formatted = Number.isInteger(pounds)
    ? pounds.toLocaleString("en-US")
    : pounds.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return negative ? `-${formatted}` : formatted;
}

export function egpFixed(pt: number | string = 0): string {
  const num = Number(pt) || 0;
  const negative = num < 0;
  const pounds = Math.abs(num) / 100;
  const formatted = pounds.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return negative ? `-${formatted}` : formatted;
}

export function signedEgp(pt: number | string = 0): string {
  const num = Number(pt) || 0;
  if (num > 0) return `+${egp(num)}`;
  if (num < 0) return `-${egp(Math.abs(num))}`;
  return "0";
}

export function egpNumber(pt: number | string = 0): number {
  return (Number(pt) || 0) / 100;
}

export function fromEgpInput(pt: number | string = 0): string {
  const n = Number(pt) || 0;
  return n ? String(n / 100) : "";
}

export function compactEgp(pt: number | string = 0): string {
  const pounds = (Number(pt) || 0) / 100;
  const abs = Math.abs(pounds);
  const sign = pounds < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}${(abs / 1_000).toFixed(1)}k`;
  return `${sign}${Math.round(abs)}`;
}

export function formatNumber(val: number | string = 0, maxDecimals = 2): string {
  const n = Number(val) || 0;
  return Number.isInteger(n)
    ? n.toLocaleString("en-US")
    : n.toLocaleString("en-US", { maximumFractionDigits: maxDecimals });
}

export function entryTime(entry?: Pick<Entry, "time" | "logged"> | null): string {
  if (!entry) return "";
  if (entry.time) return entry.time;
  if (!entry.logged) return "";
  const [, loggedTime] = String(entry.logged).split(" ");
  return loggedTime || "";
}

export function entryWhen(entry?: Pick<Entry, "date" | "time" | "logged"> | null): string {
  const ltr = (s: string) => `\u2066${s}\u2069`;
  if (!entry?.date) return "—";
  const time = entryTime(entry);
  return ltr(time ? `${entry.date} · ${time}` : entry.date);
}

export function entrySavedAt(
  entry?: Pick<Entry, "date" | "time" | "logged"> | null,
  savedAtFormatter?: (val: string) => string,
): string {
  const ltr = (s: string) => `\u2066${s}\u2069`;
  if (!entry?.logged) return entryWhen(entry);
  return savedAtFormatter ? savedAtFormatter(ltr(entry.logged)) : ltr(entry.logged);
}

export function isoTodayCairo(): string {
  try {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: "Africa/Cairo",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date());
  } catch {
    return new Date().toISOString().slice(0, 10);
  }
}

export function isoTimeCairo(): string {
  try {
    return new Intl.DateTimeFormat("en-GB", {
      timeZone: "Africa/Cairo",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date());
  } catch {
    return new Date().toISOString().slice(11, 16);
  }
}

export function shortId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function randomHex12(): string {
  const bytes = new Uint8Array(6);
  if (typeof crypto !== "undefined" && crypto.getRandomValues) {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < 6; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function splitCategoryParts(cat = ""): string[] {
  if (!cat) return [];
  return String(cat)
    .split(" › ")
    .map((p) => p.trim())
    .filter(Boolean);
}

export function kindTone(kind?: string): KindTone {
  if (kind === "income" || kind === "from_person" || kind === "refund") return "positive";
  if (kind === "goal") return "brand";
  if (kind === "fixed") return "warning";
  if (kind === "to_person") return "negative";
  return "neutral";
}
