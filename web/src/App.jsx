import { useCallback, useEffect, useState } from "react";
import { AppShell } from "./components/AppShell.jsx";
import { CommandPalette } from "./components/CommandPalette.jsx";
import { EntryFormSheet } from "./components/EntrySheet.jsx";
import { api, notifyDataChanged, onDataChanged } from "./lib/api.js";
import { ChartsScreen } from "./screens/ChartsScreen.jsx";
import { ChatScreen } from "./screens/ChatScreen.jsx";
import { EntriesScreen } from "./screens/EntriesScreen.jsx";
import { HomeScreen } from "./screens/HomeScreen.jsx";
import { ImportScreen } from "./screens/ImportScreen.jsx";
import { InboxScreen } from "./screens/InboxScreen.jsx";
import { InvestmentsScreen } from "./screens/InvestmentsScreen.jsx";
import { PeopleScreen } from "./screens/PeopleScreen.jsx";
import { PlannerScreen } from "./screens/PlannerScreen.jsx";
import { SettingsScreen } from "./screens/SettingsScreen.jsx";
import { TracesScreen } from "./screens/TracesScreen.jsx";

const VALID_TABS = [
  "home",
  "entries",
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

  const loadMeta = useCallback(async () => {
    try {
      const [homeRes, inboxRes, plannerRes] = await Promise.allSettled([
        api("home"),
        api("inbox"),
        api("planner"),
      ]);
      const home = homeRes.status === "fulfilled" ? homeRes.value : null;
      const inbox = inboxRes.status === "fulfilled" ? inboxRes.value : null;
      const planner = plannerRes.status === "fulfilled" ? plannerRes.value : null;

      setCounts({
        inbox: (inbox?.proposals || []).length,
        planner: home?.unsplit_count ?? (planner?.unsplit || []).length,
      });

      if (home || planner) {
        setRefData({
          accounts: home?.accounts || [],
          categories: home?.categories || [],
          goals: planner?.goals || [],
          people: home?.people || [],
        });
      }
    } catch {
      // Meta badge loading stays silent; active screen handles explicit errors.
    }
  }, []);

  useEffect(() => {
    loadMeta();
    return onDataChanged(loadMeta);
  }, [loadMeta]);

  const renderScreen = () => {
    switch (tab) {
      case "home":
        return (
          <HomeScreen
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
          />
        );
      case "entries":
        return (
          <EntriesScreen
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
          />
        );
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
        return <SettingsScreen />;
      default:
        return (
          <HomeScreen
            onNavigate={navigate}
            onOpenNewEntry={() => setNewEntryOpen(true)}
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
        {renderScreen()}
      </AppShell>

      <CommandPalette
        open={cmdOpen}
        onOpenChange={setCmdOpen}
        onNavigate={navigate}
        onOpenNewEntry={() => setNewEntryOpen(true)}
      />

      <EntryFormSheet
        open={newEntryOpen}
        onClose={() => setNewEntryOpen(false)}
        accounts={refData.accounts}
        categories={refData.categories}
        goals={refData.goals}
        people={refData.people}
        onSaved={() => {
          setNewEntryOpen(false);
          notifyDataChanged();
        }}
      />
    </>
  );
}
