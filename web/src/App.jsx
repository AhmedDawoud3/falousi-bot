import { useEffect, useState } from "react";
import { useLang } from "./i18n";
import Charts from "./screens/Charts";
import Entries from "./screens/Entries";
import Home from "./screens/Home";
import Planner from "./screens/Planner";
import Inbox from "./screens/Inbox";
import { Investments, People, Settings } from "./screens/Other";

const SCREENS = { home: Home, entries: Entries, charts: Charts, planner: Planner, investments: Investments, people: People, inbox: Inbox, settings: Settings };
const MAIN_TABS = ["home", "entries", "charts", "planner", "more"];
const MORE_TABS = ["investments", "people", "inbox", "settings"];

function currentScreen() {
  const name = location.hash.slice(1);
  return SCREENS[name] || name === "more" ? name : "home";
}

const ICONS = {
  home: "M4 11l8-7 8 7v9h-5v-6H9v6H4z",
  entries: "M5 5h14M5 10h14M5 15h14M5 20h9",
  charts: "M5 20V10M12 20V4M19 20v-7",
  planner: "M12 3l3 6 6 1-4.5 4.5L18 21l-6-3-6 3 1.5-6.5L3 10l6-1z",
  more: "M5 12h.01M12 12h.01M19 12h.01",
};

function Tabs({ screen }) {
  const { t } = useLang();
  const active = MORE_TABS.includes(screen) ? "more" : screen;
  return (
    <nav aria-label={t("more")} className="fixed bottom-0 inset-x-0 bg-panel border-t border-line z-10" style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}>
      <div className="max-w-2xl mx-auto grid grid-cols-5">
        {MAIN_TABS.map((name) => (
          <a key={name} href={`#${name}`} aria-current={active === name ? "page" : undefined} className={`grid justify-items-center gap-0.5 py-2 text-xs ${active === name ? "text-brand font-semibold" : "text-muted"}`}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === "more" ? 3 : 1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d={ICONS[name]} />
            </svg>
            {t(name)}
          </a>
        ))}
      </div>
    </nav>
  );
}

function More() {
  const { t } = useLang();
  return (
    <div className="grid gap-2">
      {MORE_TABS.map((name) => (
        <a key={name} href={`#${name}`} className="bg-panel border border-line rounded-lg p-4 font-medium">
          {t(name)}
        </a>
      ))}
    </div>
  );
}

export default function App() {
  const { t } = useLang();
  const [screen, setScreen] = useState(currentScreen);
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => {
    const onHash = () => {
      setScreen(currentScreen());
      window.scrollTo(0, 0);
    };
    const onSignedOut = () => setSignedOut(true);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("signed-out", onSignedOut);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("signed-out", onSignedOut);
    };
  }, []);
  if (signedOut) {
    return (
      <main className="min-h-screen grid place-items-center p-6 text-center">
        <div className="grid gap-2">
          <h1 className="text-3xl font-bold text-brand">فلوسي</h1>
          <p>{t("signedOut")}</p>
        </div>
      </main>
    );
  }
  const Screen = screen === "more" ? More : SCREENS[screen];
  return (
    <>
      <main className="max-w-2xl mx-auto pt-4 pb-24" style={{ paddingLeft: "max(16px, env(safe-area-inset-left, 0px))", paddingRight: "max(16px, env(safe-area-inset-right, 0px))" }}>
        <Screen />
      </main>
      <Tabs screen={screen} />
    </>
  );
}
