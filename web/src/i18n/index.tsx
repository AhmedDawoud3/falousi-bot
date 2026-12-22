import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Dict, Language, ResolvedTheme, ThemeMode } from "@/types/domain";
import { catLabel, catPathLabel, subscribers, translateDynamicText } from "./translate";

const LOCALE_CACHE: Partial<Record<Language, Dict>> = {};

export async function ensureLocale(lang: Language | string): Promise<Dict> {
  const chosen: Language = lang === "en" ? "en" : "ar";
  if (LOCALE_CACHE[chosen]) return LOCALE_CACHE[chosen] as Dict;
  const mod = chosen === "en" ? await import("./en") : await import("./ar");
  const dict = (mod as Record<string, Dict>)[chosen];
  LOCALE_CACHE[chosen] = dict;
  return dict;
}

function readInitialLang(): Language {
  try {
    return localStorage.getItem("falousi.lang") === "en" ? "en" : "ar";
  } catch {
    return "ar";
  }
}

function readInitialTheme(): ThemeMode {
  try {
    const saved = localStorage.getItem("falousi.theme");
    return saved === "light" || saved === "system" ? saved : "dark";
  } catch {
    return "dark";
  }
}

function resolveEffectiveTheme(theme: ThemeMode): ResolvedTheme {
  if (theme === "light" || theme === "dark") return theme;
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return "dark";
}

export interface LanguageContextValue {
  lang: Language;
  t: Dict;
  tr: (v: unknown) => string;
  setLang: (nextLang: Language | string) => Promise<void>;
  theme: ThemeMode;
  resolvedTheme: ResolvedTheme;
  setTheme: (nextTheme: ThemeMode) => void;
}

const LanguageContext = createContext<LanguageContextValue>({
  lang: "ar",
  t: {},
  tr: (v) => (v == null ? "" : String(v)),
  setLang: async () => {},
  theme: "dark",
  resolvedTheme: "dark",
  setTheme: () => {},
});

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Language>(readInitialLang);
  const [theme, setThemeState] = useState<ThemeMode>(readInitialTheme);
  const [resolvedTheme, setResolvedTheme] = useState<ResolvedTheme>(() =>
    resolveEffectiveTheme(readInitialTheme()),
  );
  const [trTick, setTrTick] = useState(0);
  const langReqRef = useRef(0);

  useEffect(() => {
    const fn = () => setTrTick((n) => n + 1);
    subscribers.add(fn);
    return () => {
      subscribers.delete(fn);
    };
  }, []);

  useEffect(() => {
    const chosen: Language = lang === "en" ? "en" : "ar";
    document.documentElement.lang = chosen;
    document.documentElement.dir = chosen === "ar" ? "rtl" : "ltr";
    localStorage.setItem("falousi.lang", chosen);
  }, [lang]);

  useEffect(() => {
    localStorage.setItem("falousi.theme", theme);
    const apply = () => {
      const effective = resolveEffectiveTheme(theme);
      setResolvedTheme(effective);
      document.documentElement.dataset.theme = effective;
      const themeMetas = document.querySelectorAll('meta[name="theme-color"]');
      const color = effective === "dark" ? "#0b0d0c" : "#f3f5f3";
      for (const m of themeMetas) m.setAttribute("content", color);
    };
    apply();
    if (theme === "system" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      mq.addEventListener?.("change", apply);
      return () => mq.removeEventListener?.("change", apply);
    }
    return undefined;
  }, [theme]);

  const setLang = useCallback(async (nextLang: Language | string) => {
    const chosen: Language = nextLang === "en" ? "en" : "ar";
    const req = ++langReqRef.current;
    await ensureLocale(chosen);
    if (langReqRef.current === req) {
      setLangState(chosen);
    }
  }, []);

  // biome-ignore lint/correctness/useExhaustiveDependencies: trTick invalidates memoized translator on async cache updates
  const tr = useCallback((v: unknown) => translateDynamicText(v, lang), [lang, trTick]);
  const t: Dict = LOCALE_CACHE[lang] || LOCALE_CACHE.ar || LOCALE_CACHE.en || {};

  const value = useMemo<LanguageContextValue>(
    () => ({
      lang,
      t,
      tr,
      setLang,
      theme,
      resolvedTheme,
      setTheme: setThemeState,
    }),
    [lang, t, tr, setLang, theme, resolvedTheme],
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageContextValue {
  return useContext(LanguageContext);
}

export { catLabel, catPathLabel, translateDynamicText };
