import { api } from "@/api/api";
import { getDataMode } from "@/api/dataMode";
import type { CategoryNode, Language } from "@/types/domain";

const SEED_AR_TO_EN: Record<string, string> = {
  فلوس: "Money",
  كاش: "Cash",
  بنك: "Bank",
  "بنك CIB": "CIB Bank",
  "إنستا باي / محفظة": "InstaPay / Wallet",
  "إنستا باي": "InstaPay",
  "فودافون كاش": "Vodafone Cash",
  ثاندر: "Thndr",
  محفظة: "Wallet",
  "أكل وشرب": "Food & Dining",
  قهوة: "Coffee",
  عشاء: "Dinner",
  "قهوة الصبح": "Morning Coffee",
  مواصلات: "Transport",
  تسوق: "Shopping",
  "بيت وفواتير": "Home & Bills",
  صحة: "Health",
  ترفيه: "Entertainment",
  أحمد: "Ahmed",
  "أحمد طارق": "Ahmed Tarek",
  سارة: "Sara",
  "سارة محمود": "Sara Mahmoud",
  كريم: "Karim",
  "كريم حسن": "Karim Hassan",
};

const SEED_EN_TO_AR: Record<string, string> = Object.fromEntries(
  Object.entries(SEED_AR_TO_EN).map(([ar, en]) => [en.toLowerCase(), ar]),
);

const ARABIC_CHAR_RE = /[\u0600-\u06FF]/;
const LATIN_WORD_RE = /[A-Za-z]{2,}/;

function loadCache(lang: Language): Record<string, string> {
  if (typeof localStorage === "undefined") return {};
  try {
    return JSON.parse(localStorage.getItem(`falousi.tr.${lang}`) || "{}") as Record<string, string>;
  } catch {
    return {};
  }
}

function saveCache(lang: Language, map: Record<string, string>): void {
  if (typeof localStorage === "undefined") return;
  try {
    const keys = Object.keys(map);
    const trimmed =
      keys.length > 500 ? Object.fromEntries(keys.slice(-500).map((k) => [k, map[k]])) : map;
    localStorage.setItem(`falousi.tr.${lang}`, JSON.stringify(trimmed));
  } catch {
    // ignore storage errors
  }
}

export const RUNTIME_CACHE: Record<Language, Record<string, string>> = {
  en: loadCache("en"),
  ar: loadCache("ar"),
};
const PENDING_QUEUE: Record<Language, Set<string>> = { en: new Set(), ar: new Set() };
const ATTEMPTED: Record<Language, Set<string>> = { en: new Set(), ar: new Set() };
export const subscribers = new Set<() => void>();
let flushTimer: ReturnType<typeof setTimeout> | null = null;

function notifySubscribers(): void {
  for (const fn of subscribers) fn();
}

function scheduleFlush(): void {
  if (flushTimer) return;
  flushTimer = setTimeout(async () => {
    flushTimer = null;
    for (const targetLang of ["en", "ar"] as const) {
      const batch = Array.from(PENDING_QUEUE[targetLang]).slice(0, 60);
      if (!batch.length) continue;
      for (const item of batch) {
        PENDING_QUEUE[targetLang].delete(item);
        ATTEMPTED[targetLang].add(item);
      }
      if (getDataMode()) continue;
      try {
        const res = await api<{ translations?: Record<string, string> }>("translate", {
          method: "POST",
          body: { target: targetLang, texts: batch },
        });
        if (res?.translations && typeof res.translations === "object") {
          let changed = false;
          for (const [src, translated] of Object.entries(res.translations)) {
            if (translated && typeof translated === "string") {
              RUNTIME_CACHE[targetLang][src] = translated;
              changed = true;
            }
          }
          if (changed) {
            saveCache(targetLang, RUNTIME_CACHE[targetLang]);
            notifySubscribers();
          }
        }
      } catch {
        // leave untranslated offline
      }
    }
  }, 60);
}

export function translateDynamicText(rawText: unknown, targetLang: Language | string): string {
  if (rawText === null || rawText === undefined) return "";
  const text = String(rawText);
  const trimmed = text.trim();
  if (!trimmed) return text;
  if (trimmed.includes(" › ")) {
    return trimmed
      .split(" › ")
      .map((part) => translateDynamicText(part, targetLang))
      .join(" › ");
  }

  if (targetLang === "en") {
    if (!ARABIC_CHAR_RE.test(trimmed)) return text;
    if (SEED_AR_TO_EN[trimmed]) return SEED_AR_TO_EN[trimmed];
    if (RUNTIME_CACHE.en[trimmed]) return RUNTIME_CACHE.en[trimmed];
    if (!ATTEMPTED.en.has(trimmed) && !getDataMode()) {
      PENDING_QUEUE.en.add(trimmed);
      scheduleFlush();
    }
    return text;
  }

  if (targetLang === "ar") {
    if (ARABIC_CHAR_RE.test(trimmed) || !LATIN_WORD_RE.test(trimmed)) return text;
    const low = trimmed.toLowerCase();
    if (SEED_EN_TO_AR[low]) return SEED_EN_TO_AR[low];
    if (RUNTIME_CACHE.ar[trimmed]) return RUNTIME_CACHE.ar[trimmed];
    if (!ATTEMPTED.ar.has(trimmed) && !getDataMode()) {
      PENDING_QUEUE.ar.add(trimmed);
      scheduleFlush();
    }
    return text;
  }

  return text;
}

export function catLabel(
  node: CategoryNode | string | null | undefined,
  lang: Language | string = "ar",
): string {
  if (!node) return "";
  if (typeof node === "string") return translateDynamicText(node, lang);
  const en = node.name_en || "";
  const ar = node.name_ar || "";
  if (lang === "en") return en || translateDynamicText(node.name || ar || "", "en");
  return ar || node.name || translateDynamicText(en, "ar");
}

export function catPathLabel(
  node: CategoryNode | string | null | undefined,
  lang: Language | string = "ar",
): string {
  if (!node) return "";
  if (typeof node === "string") return translateDynamicText(node, lang);
  const path = (lang === "en" ? node.path_en : node.path_ar) || node.path || "";
  if (typeof path === "string" && path) {
    return path
      .split(" › ")
      .map((part) => translateDynamicText(part, lang))
      .join(" › ");
  }
  return catLabel(node, lang);
}
