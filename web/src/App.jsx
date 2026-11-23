import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { AppShell } from "./components/AppShell.jsx";
import { api } from "./lib/api.js";
import { EntriesScreen } from "./screens/EntriesScreen.jsx";
import { HomeScreen } from "./screens/HomeScreen.jsx";

const CommandPalette = lazy(() =>
  import("./components/CommandPalette.jsx").then((m) => ({ default: m.CommandPalette })),
);
const EntryFormSheet = lazy(() =>
  import("./components/EntrySheet.jsx").then((m) => ({ default: m.EntryFormSheet })),
);
const ChartsScreen = lazy(() => import("./screens/ChartsScreen.jsx").then((m) => ({ default: m.ChartsScreen })));
const CategoriesScreen = lazy(() =>
  import("./screens/CategoriesScreen.jsx").then((m) => ({ default: m.CategoriesScreen })),
);
const ChatScreen = lazy(() => import("./screens/ChatScreen.jsx").then((m) => ({ default: m.ChatScreen })));
const ImportScreen = lazy(() => import("./screens/ImportScreen.jsx").then((m) => ({ default: m.ImportScreen })));
const InboxScreen = lazy(() => import("./screens/InboxScreen.jsx").then((m) => ({ default: m.InboxScreen })));
const InvestmentsScreen = lazy(() =>
  import("./screens/InvestmentsScreen.jsx").then((m) => ({ default: m.InvestmentsScreen })),
);
const PeopleScreen = lazy(() => import("./screens/PeopleScreen.jsx").then((m) => ({ default: m.PeopleScreen })));
const PlannerScreen = lazy(() => import("./screens/PlannerScreen.jsx").then((m) => ({ default: m.PlannerScreen })));
const SettingsScreen = lazy(() =>
  import("./screens/SettingsScreen.jsx").then((m) => ({ default: m.SettingsScreen })),
);
const TracesScreen = lazy(() => import("./screens/TracesScreen.jsx").then((m) => ({ default: m.TracesScreen })));

const VALID_TABS = [
  "home",
  "entries",
  "categories",
  "charts",
  "planner",
  "investments",
  "people",
  "chat",
  "inbox",
  "import",
  "traces",
  "settings",
];

function tabFromHash() {
  const raw = window.location.hash.replace(/^#\/?/, "").split("?")[0].trim();
  return VALID_TABS.includes(raw) ? raw : "home";
}

export function App() {
  const [tab, setTab] = useState(tabFromHash);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [newEntryOpen, setNewEntryOpen] = useState(false);
  const [traceToOpen, setTraceToOpen] = useState("");
  const [counts, setCounts] = useState({ inbox: 0, planner: 0 });
  const [refData, setRefData] = useState({
    accounts: [],
    categories: [],
    goals: [],
    people: [],
  });

  const navigate = useCallback((nextTab) => {
    const clean = VALID_TABS.includes(nextTab) ? nextTab : "home";
    setTab(clean);
    if (window.location.hash !== `#${clean}`) {
      window.location.hash = `#${clean}`;
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }, []);

  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    const onOpenTrace = (e) => {
      const id = typeof e.detail === "string" ? e.detail : e.detail?.id;
      if (!id) return;
      setTraceToOpen(id);
      navigate("traces");
    };
    window.addEventListener("hashchange", onHash);
    window.addEventListener("falousi:open-trace", onOpenTrace);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("falousi:open-trace", onOpenTrace);
    };
  }, [navigate]);

  const handleHomeLoaded = useCallback((home) => {
    if (!home) return;
    setCounts((prev) => ({
      ...prev,
      planner: home.unsplit_count ?? prev.planner,
    }));
    setRefData({
      accounts: home.accounts || [],
      categories: home.categories || [],
      goals: home.goals || [],
      people: home.people || [],
    });
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function loadInitial() {
      try {
        const requests = tab === "home" ? [api("inbox")] : [api("inbox"), api("home")];
        const results = await Promise.allSettled(requests);
        if (cancelled) return;
        const inbox = results[0].status === "fulfilled" ? results[0].value : null;
        const home = results[1]?.status === "fulfilled" ? results[1].value : null;
        setCounts((prev) => ({
          inbox: (inbox?.proposals || []).length,
          planner: home?.unsplit_count ?? prev.planner,
        }));
        if (home) handleHomeLoaded(home);
      } catch {
        // Meta badge loading stays silent; active screen handles explicit errors.
      }
    }
    loadInitial();
    return () => {
      cancelled = true;
    };
    // Initial shell bootstrap runs once; each mounted screen refreshes itself on data changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [handleHomeLoaded]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((prev) => !prev);
      } else if (e.key === "Escape" && cmdOpen) {
        setCmdOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [cmdOpen]);

  const renderScreen = () => {
    switch (tab) {
      case "home":
        return (
          <HomeScreen
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
            onHomeLoaded={handleHomeLoaded}
          />
        );
      case "entries":
        return (
          <EntriesScreen
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
          />
        );
      case "categories":
        return <CategoriesScreen />;
      case "charts":
        return <ChartsScreen />;
      case "planner":
        return <PlannerScreen />;
      case "investments":
        return <InvestmentsScreen />;
      case "people":
        return <PeopleScreen />;
      case "chat":
        return <ChatScreen />;
      case "inbox":
        return <InboxScreen />;
      case "import":
        return <ImportScreen />;
      case "traces":
        return (
          <TracesScreen
            initialTraceId={traceToOpen}
            onClearInitialTrace={() => setTraceToOpen("")}
          />
        );
      case "settings":
        return <SettingsScreen onNavigate={navigate} />;
      default:
        return (
          <HomeScreen
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
            onHomeLoaded={handleHomeLoaded}
          />
        );
    }
  };

  return (
    <>
      <AppShell
        activeTab={tab}
        counts={counts}
        onNavigate={navigate}
        onOpenCommand={() => setCmdOpen(true)}
        onOpenNewEntry={() => setNewEntryOpen(true)}
      >
        <Suspense fallback={<div className="py-12 text-center text-sm text-muted">…</div>}>
          {renderScreen()}
        </Suspense>
      </AppShell>

      {cmdOpen && (
        <Suspense fallback={null}>
          <CommandPalette
            open={cmdOpen}
            onOpenChange={setCmdOpen}
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
          />
        </Suspense>
      )}

      {newEntryOpen && (
        <Suspense fallback={null}>
          <EntryFormSheet
            open={newEntryOpen}
            onClose={() => setNewEntryOpen(false)}
            accounts={refData.accounts}
            categories={refData.categories}
            goals={refData.goals}
            people={refData.people}
            onSaved={() => setNewEntryOpen(false)}
          />
        </Suspense>
      )}
    </>
  );
}
