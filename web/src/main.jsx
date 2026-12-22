import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Toaster } from "sonner";

import "@fontsource/ibm-plex-sans-arabic/arabic-400.css";
import "@fontsource/ibm-plex-sans-arabic/arabic-500.css";
import "@fontsource/ibm-plex-sans-arabic/arabic-600.css";
import "@fontsource/ibm-plex-sans-arabic/arabic-700.css";
import "@fontsource/ibm-plex-sans-arabic/latin-400.css";
import "@fontsource/ibm-plex-sans-arabic/latin-500.css";
import "@fontsource/ibm-plex-sans-arabic/latin-600.css";
import "@fontsource/ibm-plex-sans-arabic/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/ibm-plex-mono/latin-600.css";
import "./index.css";

import { App } from "./App.jsx";
import { AuthBootstrap } from "./auth/AuthBootstrap.jsx";
import { ensureLocale, LanguageProvider, useLanguage } from "./i18n/index.jsx";

function AppToaster() {
  const { lang } = useLanguage();
  const dir = lang === "en" ? "ltr" : "rtl";
  return (
    <Toaster
      position={dir === "rtl" ? "top-left" : "top-right"}
      dir={dir}
      visibleToasts={2}
      closeButton
      duration={2500}
      offset="12px"
      toastOptions={{
        style: {
          background: "var(--surface)",
          color: "var(--ink)",
          border: "1px solid var(--border)",
          fontFamily: "var(--font-sans, inherit)",
          fontSize: "13px",
          padding: "10px 12px",
        },
      }}
    />
  );
}

window.addEventListener("vite:preloadError", (event) => {
  if (!sessionStorage.getItem("falousi.chunkReload")) {
    event.preventDefault();
    sessionStorage.setItem("falousi.chunkReload", "1");
    window.location.reload();
  }
});

window.addEventListener("load", () => {
  sessionStorage.removeItem("falousi.chunkReload");
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
});

function getInitialLang() {
  try {
    return localStorage.getItem("falousi.lang") === "en" ? "en" : "ar";
  } catch {
    return "ar";
  }
}

async function boot() {
  await ensureLocale(getInitialLang());
  createRoot(document.getElementById("root")).render(
    <StrictMode>
      <LanguageProvider>
        <AuthBootstrap>
          <App />
        </AuthBootstrap>
        <AppToaster />
      </LanguageProvider>
    </StrictMode>,
  );
}

boot();
