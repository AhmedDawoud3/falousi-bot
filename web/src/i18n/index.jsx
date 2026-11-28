import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ar } from "./ar.js";
import { en } from "./en.js";
import { catLabel, catPathLabel, subscribers, translateDynamicText } from "./translate.js";

export const TEXT = { ar, en };

function resolveEffectiveTheme(theme) {
  if (theme === "light" || theme === "dark") return theme;
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return "dark";
}

const LanguageContext = createContext({
  lang: "ar",
  t: TEXT.ar,
  tr: (v) => v ?? "",
  setLang: () => {},
  theme: "dark",
  resolvedTheme: "dark",
  setTheme: () => {},
});

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() => localStorage.getItem("falousi.lang") || "ar");
  const [theme, setThemeState] = useState(() => localStorage.getItem("falousi.theme") || "dark");
  const [resolvedTheme, setResolvedTheme] = useState(() =>
    resolveEffectiveTheme(localStorage.getItem("falousi.theme") || "dark"),
  );
  const [trTick, setTrTick] = useState(0);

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
      const color = effective === "dark" ? "#0a0b0a" : "#f6f6f4";
      for (const m of themeMetas) m.setAttribute("content", color);
    };
    apply();
    if (theme === "system" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      mq.addEventListener?.("change", apply);
      return () => mq.removeEventListener?.("change", apply);
    }
  }, [theme]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: trTick invalidates memoized translator on async cache updates
  const tr = useCallback((v) => translateDynamicText(v, lang), [lang, trTick]);
  const t = TEXT[lang] || TEXT.ar;

  return (
    <LanguageContext.Provider
      value={{
        lang,
        t,
        tr,
        setLang: setLangState,
        theme,
        resolvedTheme,
        setTheme: setThemeState,
      }}
    >
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}

export { catLabel, catPathLabel, translateDynamicText };
