import { useCallback, useEffect, useState } from "react";
import { Toaster } from "sonner";
import clsx from "clsx";
import { CommandMenu, QuickCapture } from "./QuickCapture.jsx";
import { useLanguage } from "./i18n.jsx";
import { api } from "./lib.js";
import { Charts } from "./screens/Charts.jsx";
import { Chat } from "./screens/Chat.jsx";
import { Entries } from "./screens/Entries.jsx";
import { Home } from "./screens/Home.jsx";
import { Import } from "./screens/Import.jsx";
import { Inbox } from "./screens/Inbox.jsx";
import { Investments, People, Settings } from "./screens/Other.jsx";
import { Planner } from "./screens/Planner.jsx";
import { Traces } from "./screens/Traces.jsx";
import { Badge, Button, Icon, Sheet } from "./ui.jsx";
import { getDataMode, setDataMode } from "./worstData.js";

const PRIMARY_MOBILE_TABS = ["home", "entries", "charts", "planner"];
const SECONDARY_MOBILE_VIEWS = ["import", "chat", "investments", "people", "inbox", "traces", "settings"];

const DESKTOP_GROUPS = [
  { labelKey: "navDaily", items: ["home", "entries", "import", "charts"] },
  { labelKey: "navWealth", items: ["planner", "investments", "people"] },
  { labelKey: "navSystem", items: ["chat", "inbox", "traces", "settings"] },
];

export default function App() {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();
  const [screen, setScreen] = useState(() => {
    if (typeof window !== "undefined") {
      const qView = new URLSearchParams(window.location.search).get("view");
      if (
        qView &&
        [...PRIMARY_MOBILE_TABS, ...SECONDARY_MOBILE_VIEWS].includes(qView)
      ) {
        return qView;
      }
    }
    return "home";
  });
  const [moreOpen, setMoreOpen] = useState(false);
  const [openEntrySheet, setOpenEntrySheet] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [meta, setMeta] = useState(null);
  const [proposalsCount, setProposalsCount] = useState(0);
  const [dataMode, setDataModeState] = useState(() => getDataMode());
  const [openedTrace, setOpenedTrace] = useState({ id: null, count: 0 });

  useEffect(() => {
    const onOpen = (event) => {
      setOpenedTrace((old) => ({ id: event.detail, count: old.count + 1 }));
      setScreen("traces");
      setMoreOpen(false);
    };
    window.addEventListener("falousi:open-trace", onOpen);
    return () => window.removeEventListener("falousi:open-trace", onOpen);
  }, []);

  const loadMeta = useCallback(() => {
    api("home")
      .then((res) => setMeta(res))
      .catch(() => {});
    api("inbox")
      .then((res) => setProposalsCount((res.proposals || []).length))
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadMeta();
    const onChanged = () => {
      setDataModeState(getDataMode());
      loadMeta();
    };
    window.addEventListener("falousi:data-changed", onChanged);
    return () => window.removeEventListener("falousi:data-changed", onChanged);
  }, [loadMeta]);

  function chooseScreen(next) {
    setOpenedTrace((old) => ({ id: null, count: old.count + 1 }));
    setScreen(next);
    setMoreOpen(false);
  }

  const isSecondaryActive = SECONDARY_MOBILE_VIEWS.includes(screen);

  return (
    <div className="min-h-dvh bg-ground text-ink md:grid md:grid-cols-[232px_minmax(0,1fr)]">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:flex-col md:justify-between p-3.5 border-e border-line bg-ground sticky top-0 h-dvh select-none">
        <div className="space-y-4 overflow-y-auto">
          <div className="px-2 pt-1 flex items-center justify-between gap-2">
            <div className="inline-flex items-center gap-2">
              <span className="w-2.5 h-2.5 rounded-full bg-brand shrink-0" />
              <span className="text-lg font-bold text-ink leading-tight">
                {t.brand}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              title={t.commandPlaceholder}
              className="pressable h-7 px-2 rounded bg-surface border border-line text-xs num text-muted hover:text-ink inline-flex items-center gap-1"
            >
              <span>⌘K</span>
            </button>
          </div>

          <nav className="space-y-4">
            {DESKTOP_GROUPS.map((group) => (
              <div key={group.labelKey} className="space-y-1">
                <div className="px-2.5 text-xs font-semibold text-faint">
                  {t[group.labelKey]}
                </div>
                <div className="space-y-0.5">
                  {group.items.map((item) => {
                    const active = screen === item;
                    return (
                      <button
                        key={item}
                        type="button"
                        onClick={() => chooseScreen(item)}
                        className={clsx(
                          "pressable w-full px-2.5 py-2 rounded-md text-[13px] flex items-center justify-between gap-2 transition-colors",
                          active
                            ? "bg-surface text-ink font-semibold border border-line"
                            : "text-muted hover:text-ink hover-active border border-transparent"
                        )}
                      >
                        <span className="inline-flex items-center gap-2.5 truncate">
                          <Icon
                            name={item}
                            className={clsx(
                              "w-4 h-4 shrink-0",
                              active ? "text-brand" : "text-muted"
                            )}
                          />
                          <span className="truncate">{t.nav[item]}</span>
                        </span>
                        {item === "inbox" && proposalsCount > 0 && (
                          <Badge tone="brand" className="num">
                            {proposalsCount}
                          </Badge>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>
        </div>

        <div className="pt-3 border-t border-line flex items-center justify-between gap-1.5">
          <button
            type="button"
            onClick={() => setLang(lang === "ar" ? "en" : "ar")}
            className="pressable flex-1 h-8 px-2.5 rounded-md bg-surface border border-line text-xs font-medium text-muted hover:text-ink inline-flex items-center justify-center gap-1.5"
          >
            <Icon name="globe" className="w-3.5 h-3.5" />
            <span>{lang === "ar" ? t.english : t.arabic}</span>
          </button>
          <button
            type="button"
            onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
            aria-label={t.themeLabel}
            className="pressable w-8 h-8 rounded-md bg-surface border border-line text-muted hover:text-ink inline-flex items-center justify-center"
          >
            <Icon
              name={resolvedTheme === "dark" ? "sun" : "moon"}
              className="w-4 h-4"
            />
          </button>
        </div>
      </aside>

      {/* Main Framed Sheet Area */}
      <div className="min-w-0 flex flex-col md:p-3">
        {/* Mobile Compact Header */}
        <header className="md:hidden sticky top-0 z-30 h-12 px-4 bg-surface border-b border-line flex items-center justify-between gap-2 pt-safe">
          <div className="flex items-center gap-2 min-w-0">
            <span className="w-2 h-2 rounded-full bg-brand shrink-0" />
            <span className="font-semibold text-[13px] text-muted">{t.brand}</span>
            <span className="text-faint">/</span>
            <span className="text-[13px] font-medium text-ink truncate">
              {t.nav[screen]}
            </span>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => setLang(lang === "ar" ? "en" : "ar")}
              className="pressable h-7 px-2 rounded bg-raised border border-line text-[13px] font-medium text-muted hover:text-ink"
            >
              {lang === "ar" ? "EN" : "ع"}
            </button>
            <button
              type="button"
              onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
              aria-label={t.themeLabel}
              className="pressable w-7 h-7 rounded bg-raised border border-line text-muted hover:text-ink inline-flex items-center justify-center"
            >
              <Icon
                name={resolvedTheme === "dark" ? "sun" : "moon"}
                className="w-3.5 h-3.5"
              />
            </button>
          </div>
        </header>

        {/* Framed Sheet Container */}
        <div className="flex-1 bg-surface md:border md:border-line md:rounded-xl flex flex-col min-w-0">
          {/* Sheet Header (Visible on both mobile & desktop so every viewport has a clear h1) */}
          <header className="flex items-center justify-between gap-4 px-4 py-3 md:px-5 md:py-3.5 border-b border-line">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="text-lg md:text-xl font-bold text-ink">{t.nav[screen]}</h1>
                {meta?.month && (
                  <Badge tone="neutral" className="num">
                    {meta.month}
                  </Badge>
                )}
              </div>
              <p className="text-[13px] text-muted mt-0.5">{t.navDesc[screen]}</p>
            </div>
            <div className="hidden md:flex items-center gap-2 shrink-0">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setCmdOpen(true)}
              >
                <Icon name="search" className="w-3.5 h-3.5" />
                <span>⌘K</span>
              </Button>
              <Button size="sm" onClick={() => setOpenEntrySheet(true)}>
                <Icon name="plus" className="w-3.5 h-3.5" />
                <span>{t.addEntry}</span>
              </Button>
            </div>
          </header>

          {/* Desktop Persistent Quick Capture Bar */}
          <div className="hidden md:block px-5 pt-4 max-w-[1240px] w-full mx-auto">
            <QuickCapture
              variant="desktop"
              meta={meta}
              onRefresh={loadMeta}
              openEntrySheet={openEntrySheet}
              setOpenEntrySheet={setOpenEntrySheet}
            />
          </div>

          {/* Active Screen Canvas */}
          <main className="flex-1 px-4 py-3.5 md:px-5 md:py-4 pb-36 md:pb-6 max-w-[1240px] w-full mx-auto">
            {screen === "home" && (
              <Home
                onNavigate={chooseScreen}
                onOpenEntry={() => setOpenEntrySheet(true)}
                onMetaLoaded={setMeta}
              />
            )}
            {screen === "entries" && (
              <Entries onOpenEntry={() => setOpenEntrySheet(true)} onImport={() => chooseScreen("import")} />
            )}
            {screen === "chat" && <Chat />}
            {screen === "import" && <Import />}
            {screen === "charts" && <Charts />}
            {screen === "planner" && <Planner />}
            {screen === "investments" && <Investments />}
            {screen === "people" && <People />}
            {screen === "inbox" && <Inbox onProposalsCount={setProposalsCount} />}
            {screen === "traces" && <Traces key={openedTrace.count} openId={openedTrace.id} />}
            {screen === "settings" && <Settings />}
          </main>
        </div>
      </div>

      {/* Mobile Thumb-Zone Quick Capture Dock + 4-Tab Bar */}
      <div className="md:hidden fixed inset-x-0 bottom-0 z-40 flex flex-col">
        <QuickCapture
          variant="mobile"
          meta={meta}
          onRefresh={loadMeta}
          openEntrySheet={openEntrySheet}
          setOpenEntrySheet={setOpenEntrySheet}
        />

        <nav className="bg-surface border-t border-line grid grid-cols-5 px-3 pb-safe">
          {PRIMARY_MOBILE_TABS.map((item) => {
            const active = screen === item && !moreOpen;
            return (
              <button
                key={item}
                type="button"
                onClick={() => chooseScreen(item)}
                className={clsx(
                  "pressable py-2 px-1 flex flex-col items-center justify-center gap-1 text-xs font-medium transition-colors",
                  active ? "text-brand font-semibold" : "text-muted"
                )}
              >
                <Icon name={item} className="w-4 h-4" />
                <span className="truncate max-w-full">{t.nav[item]}</span>
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => setMoreOpen((v) => !v)}
            className={clsx(
              "pressable py-2 px-1 flex flex-col items-center justify-center gap-1 text-xs font-medium relative transition-colors",
              isSecondaryActive || moreOpen ? "text-brand font-semibold" : "text-muted"
            )}
          >
            <Icon name="more" className="w-4 h-4" />
            <span className="truncate max-w-full">{t.nav.more}</span>
            {proposalsCount > 0 && (
              <span className="w-2 h-2 rounded-full bg-brand absolute top-1.5 end-4" />
            )}
          </button>
        </nav>
      </div>

      {/* Mobile Secondary Views Sheet */}
      <Sheet
        open={moreOpen}
        onClose={() => setMoreOpen(false)}
        title={t.nav.more}
        subtitle={t.subtitle}
      >
        <div className="grid grid-cols-1 gap-2">
          {SECONDARY_MOBILE_VIEWS.map((item) => {
            const active = screen === item;
            return (
              <button
                key={item}
                type="button"
                onClick={() => chooseScreen(item)}
                className={clsx(
                  "pressable w-full p-3 rounded-md border text-start flex items-center justify-between gap-3",
                  active
                    ? "bg-active border-ink text-ink"
                    : "bg-raised border-rule text-ink hover-surface"
                )}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <span className="w-8 h-8 rounded-md bg-surface border border-line inline-flex items-center justify-center text-brand shrink-0">
                    <Icon name={item} className="w-4 h-4" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-ink">{t.nav[item]}</div>
                    <div className="text-xs text-muted truncate">{t.navDesc[item]}</div>
                  </div>
                </div>
                {item === "inbox" && proposalsCount > 0 && (
                  <Badge tone="brand" className="num">
                    {proposalsCount}
                  </Badge>
                )}
              </button>
            );
          })}
        </div>
      </Sheet>

      {/* Command Palette (⌘K) */}
      <CommandMenu
        open={cmdOpen}
        setOpen={setCmdOpen}
        onNavigate={chooseScreen}
        onOpenEntry={() => setOpenEntrySheet(true)}
        currentMonth={meta?.month}
      />

      {/* Dev-only break-ui data boundary pill */}
      {dataMode && (
        <div
          data-ui="data-mode"
          className="hidden lg:flex fixed bottom-4 start-6 z-50 bg-surface border border-line rounded-full px-2.5 py-1 items-center gap-1 text-[13px]"
        >
          <span className="text-muted font-medium px-1">{t.dataModeLabel}:</span>
          {["demo", "worst", "empty"].map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => {
                setDataMode(m);
                setDataModeState(m);
              }}
              className={clsx(
                "px-2 py-0.5 rounded-full num transition-colors",
                dataMode === m ? "bg-primary text-on-primary font-semibold" : "text-muted hover:text-ink"
              )}
            >
              {m}
            </button>
          ))}
        </div>
      )}

      <Toaster
        position={lang === "ar" ? "top-left" : "top-right"}
        dir={lang === "ar" ? "rtl" : "ltr"}
        theme={resolvedTheme}
        toastOptions={{
          style: {
            background: "var(--surface)",
            color: "var(--ink)",
            border: "1px solid var(--border)",
            borderRadius: "8px",
            fontSize: "13px",
          },
        }}
      />
    </div>
  );
}
