import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { catLabel, catPathLabel, subscribers, translateDynamicText } from "./translate.js";

const LOCALE_CACHE = {};

export async function ensureLocale(lang) {
  const chosen = lang === "en" ? "en" : "ar";
  if (LOCALE_CACHE[chosen]) return LOCALE_CACHE[chosen];
  const mod = chosen === "en" ? await import("./en.js") : await import("./ar.js");
  LOCALE_CACHE[chosen] = mod[chosen];
  return LOCALE_CACHE[chosen];
}

function readInitialLang() {
  try {
    return localStorage.getItem("falousi.lang") === "en" ? "en" : "ar";
  } catch {
    return "ar";
  }
}

function resolveEffectiveTheme(theme) {
  if (theme === "light" || theme === "dark") return theme;
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return "dark";
}

const LanguageContext = createContext({
  lang: "ar",
  t: {},
  tr: (v) => v ?? "",
  setLang: async () => {},
  theme: "dark",
  resolvedTheme: "dark",
  setTheme: () => {},
});

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(readInitialLang);
  const [theme, setThemeState] = useState(() => localStorage.getItem("falousi.theme") || "dark");
  const [resolvedTheme, setResolvedTheme] = useState(() =>
    resolveEffectiveTheme(localStorage.getItem("falousi.theme") || "dark"),
  );
  const [trTick, setTrTick] = useState(0);
  const langReqRef = useRef(0);

  useEffect(() => {
    const fn = () => setTrTick((n) => n + 1);
    subscribers.add(fn);
    return () => subscribers.delete(fn);
  }, []);

  useEffect(() => {
    const chosen = lang === "en" ? "en" : "ar";
    document.documentElement.lang = chosen;
    document.documentElement.dir = chosen === "ar" ? "rtl" : "ltr";
    localStorage.setItem("falousi.lang", chosen);
  }, [lang]);

  useEffect(() => {
    localStorage.setItem("falousi.theme", theme);
    const apply = () => {
      const effective = resolveEffectiveTheme(theme);
      setResolvedTheme(effective);
      if (theme === "system") {
        delete document.documentElement.dataset.theme;
      } else {
        document.documentElement.dataset.theme = theme;
      }
      const themeMetas = document.querySelectorAll('meta[name="theme-color"]');
      const color = effective === "dark" ? "#0b0d0c" : "#f5f5f2";
      for (const m of themeMetas) m.setAttribute("content", color);
    };
    apply();
    if (theme === "system" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      mq.addEventListener?.("change", apply);
      return () => mq.removeEventListener?.("change", apply);
    }
  }, [theme]);

  const setLang = useCallback(async (nextLang) => {
    const chosen = nextLang === "en" ? "en" : "ar";
    const req = ++langReqRef.current;
    await ensureLocale(chosen);
    if (langReqRef.current === req) {
      setLangState(chosen);
    }
  }, []);

  // biome-ignore lint/correctness/useExhaustiveDependencies: trTick invalidates memoized translator on async cache updates
  const tr = useCallback((v) => translateDynamicText(v, lang), [lang, trTick]);
  const t = LOCALE_CACHE[lang] || LOCALE_CACHE.ar || LOCALE_CACHE.en || {};

  const value = useMemo(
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

export function useLanguage() {
  return useContext(LanguageContext);
}

export { catLabel, catPathLabel, translateDynamicText };
