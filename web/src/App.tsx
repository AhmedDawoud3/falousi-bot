import { Component, lazy, type ReactNode, Suspense, useCallback, useEffect, useState } from "react";
import { api, dataChangedMatches, getCached, onDataChanged, subscribeKey } from "@/api/api";
import { AppShell, type NavCounts } from "@/app/AppShell";
import { prefetchRoute } from "@/app/prefetch";
import { useCurrentUser } from "@/auth/AuthContext";
import { FadeSlideView } from "@/components/aceternity";
import { HomeScreen } from "@/home/HomeScreen";
import { useLanguage } from "@/i18n";
import type { HomeData, InboxData } from "@/types/api";
import type { RefData, TabId } from "@/types/domain";
import { ErrorBlock, ScreenSkeleton } from "@/ui/ui";

interface BoundaryProps {
  resetKey: string;
  fallbackMessage: string;
  onRetry?: () => void;
  children: ReactNode;
}

class ScreenErrorBoundary extends Component<BoundaryProps, { hasError: boolean }> {
  constructor(props: BoundaryProps) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidUpdate(prevProps: BoundaryProps) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.hasError) {
      this.setState({ hasError: false });
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <ErrorBlock
          message={this.props.fallbackMessage}
          onRetry={() => {
            this.setState({ hasError: false });
            this.props.onRetry?.();
          }}
        />
      );
    }
    return this.props.children;
  }
}

const EntriesScreen = lazy(() =>
  import("@/entries/EntriesScreen").then((m) => ({ default: m.EntriesScreen })),
);
const CommandPalette = lazy(() =>
  import("@/app/CommandPalette").then((m) => ({ default: m.CommandPalette })),
);
const EntryFormSheet = lazy(() =>
  import("@/entries/EntrySheet").then((m) => ({ default: m.EntryFormSheet })),
);
const ChartsScreen = lazy(() =>
  import("@/charts/ChartsScreen").then((m) => ({ default: m.ChartsScreen })),
);
const CategoriesScreen = lazy(() =>
  import("@/categories/CategoriesScreen").then((m) => ({ default: m.CategoriesScreen })),
);
const ChatScreen = lazy(() => import("@/chat/ChatScreen").then((m) => ({ default: m.ChatScreen })));
const ImportScreen = lazy(() =>
  import("@/import/ImportScreen").then((m) => ({ default: m.ImportScreen })),
);
const InboxScreen = lazy(() =>
  import("@/inbox/InboxScreen").then((m) => ({ default: m.InboxScreen })),
);
const InvestmentsScreen = lazy(() =>
  import("@/investments/InvestmentsScreen").then((m) => ({ default: m.InvestmentsScreen })),
);
const PeopleScreen = lazy(() =>
  import("@/people/PeopleScreen").then((m) => ({ default: m.PeopleScreen })),
);
const PlannerScreen = lazy(() =>
  import("@/planner/PlannerScreen").then((m) => ({ default: m.PlannerScreen })),
);
const SettingsScreen = lazy(() =>
  import("@/settings/SettingsScreen").then((m) => ({ default: m.SettingsScreen })),
);
const TracesScreen = lazy(() =>
  import("@/traces/TracesScreen").then((m) => ({ default: m.TracesScreen })),
);
const AdminScreen = lazy(() =>
  import("@/admin/AdminScreen").then((m) => ({ default: m.AdminScreen })),
);

const VALID_TABS: TabId[] = [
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
  "admin",
  "settings",
];

const ADMIN_TABS = new Set<string>(["traces", "admin"]);

function tabFromHash(isSuperAdmin = true): TabId {
  const raw = window.location.hash.replace(/^#\/?/, "").split("?")[0].trim();
  if (!VALID_TABS.includes(raw as TabId)) return "home";
  if (!isSuperAdmin && ADMIN_TABS.has(raw)) return "home";
  return raw as TabId;
}

export function App() {
  const { t } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const [tab, setTab] = useState<TabId>(() => tabFromHash(isSuperAdmin));
  const [cmdOpen, setCmdOpen] = useState(false);
  const [newEntryOpen, setNewEntryOpen] = useState(false);
  const [traceToOpen, setTraceToOpen] = useState("");
  const [counts, setCounts] = useState<NavCounts>({ inbox: 0, planner: 0 });
  const [refData, setRefData] = useState<RefData>({
    accounts: [],
    categories: [],
    merchants: [],
    goals: [],
    people: [],
    friends: [],
  });

  const navigate = useCallback(
    (nextTab: TabId | string) => {
      const valid: TabId = VALID_TABS.includes(nextTab as TabId) ? (nextTab as TabId) : "home";
      const clean: TabId = !isSuperAdmin && ADMIN_TABS.has(valid) ? "home" : valid;
      setTab(clean);
      if (window.location.hash !== `#${clean}`) {
        window.location.hash = `#${clean}`;
      }
      window.scrollTo({ top: 0, behavior: "auto" });
    },
    [isSuperAdmin],
  );

  useEffect(() => {
    const onHash = () => setTab(tabFromHash(isSuperAdmin));
    const onOpenTrace = (e: Event) => {
      if (!isSuperAdmin) return;
      const detail = (e as CustomEvent<string | { id?: string }>).detail;
      const id = typeof detail === "string" ? detail : detail?.id;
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
  }, [navigate, isSuperAdmin]);

  const handleHomeLoaded = useCallback((home: HomeData) => {
    if (!home) return;
    setCounts((prev) => ({
      ...prev,
      planner: Number(home.unsplit_count ?? prev.planner ?? 0),
    }));
    setRefData({
      accounts: home.accounts || [],
      categories: home.categories || [],
      merchants: (home.merchant_items as RefData["merchants"]) || [],
      goals: home.goals || [],
      people: home.people || [],
      friends: home.friends || [],
    });
  }, []);

  // biome-ignore lint/correctness/useExhaustiveDependencies: initial shell bootstrap runs once; each mounted screen refreshes on data changes
  useEffect(() => {
    let cancelled = false;
    async function loadInitial() {
      try {
        const requests =
          tab === "home"
            ? [api<InboxData>("inbox")]
            : [api<InboxData>("inbox"), api<HomeData>("home")];
        const results = await Promise.allSettled(requests);
        if (cancelled) return;
        const inbox = results[0].status === "fulfilled" ? (results[0].value as InboxData) : null;
        const home = results[1]?.status === "fulfilled" ? (results[1].value as HomeData) : null;
        setCounts((prev) => ({
          inbox: (inbox?.proposals || []).length,
          planner: Number(home?.unsplit_count ?? prev.planner ?? 0),
        }));
        if (home) handleHomeLoaded(home);
      } catch {
        // Meta badge loading stays silent; active screen handles explicit errors.
      }
    }
    void loadInitial();
    return () => {
      cancelled = true;
    };
  }, [handleHomeLoaded]);

  useEffect(() => {
    const win = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    const idleFn =
      typeof win.requestIdleCallback === "function"
        ? (cb: () => void) => win.requestIdleCallback?.(cb, { timeout: 1500 }) ?? 0
        : (cb: () => void) => window.setTimeout(cb, 800);
    const cancelFn =
      typeof win.cancelIdleCallback === "function"
        ? (id: number) => win.cancelIdleCallback?.(id)
        : (id: number) => window.clearTimeout(id);
    const id = idleFn(() => prefetchRoute("entries"));
    return () => cancelFn(id);
  }, []);

  useEffect(() => {
    const unsubCache = subscribeKey("inbox", (reason) => {
      if (reason !== "set") return;
      const cached = getCached<InboxData>("inbox")?.data;
      if (cached) {
        setCounts((prev) => ({ ...prev, inbox: (cached.proposals || []).length }));
      }
    });
    const unsubChanged = onDataChanged((e) => {
      if (!dataChangedMatches(e, ["inbox"])) return;
      if (tab === "inbox") return;
      api<InboxData>("inbox")
        .then((inbox) => {
          setCounts((prev) => ({ ...prev, inbox: (inbox?.proposals || []).length }));
        })
        .catch(() => {});
    });
    return () => {
      unsubCache();
      unsubChanged();
    };
  }, [tab]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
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
        return <EntriesScreen onNavigate={navigate} onOpenNewEntry={() => setNewEntryOpen(true)} />;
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
        return isSuperAdmin ? (
          <TracesScreen
            initialTraceId={traceToOpen}
            onClearInitialTrace={() => setTraceToOpen("")}
          />
        ) : null;
      case "admin":
        return isSuperAdmin ? <AdminScreen /> : null;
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
        onPrefetch={prefetchRoute}
      >
        <ScreenErrorBoundary resetKey={tab} fallbackMessage={t.loadFailed}>
          <Suspense fallback={<ScreenSkeleton />}>
            <FadeSlideView viewKey={tab}>{renderScreen()}</FadeSlideView>
          </Suspense>
        </ScreenErrorBoundary>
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
            merchants={refData.merchants}
            goals={refData.goals}
            people={refData.people}
            friends={refData.friends}
            onSaved={() => setNewEntryOpen(false)}
          />
        </Suspense>
      )}
    </>
  );
}
