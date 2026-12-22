import { prefetchApi } from "@/api/api";
import type { TabId } from "@/types/domain";

const ROUTE_PREFETCHERS: Partial<
  Record<TabId, { load?: () => Promise<unknown>; endpoint?: string }>
> = {
  home: { endpoint: "home" },
  entries: {
    load: () => import("@/entries/EntriesScreen"),
    endpoint: "entries",
  },
  charts: {
    load: () => import("@/charts/ChartsScreen"),
    endpoint: "dashboard",
  },
  categories: {
    load: () => import("@/categories/CategoriesScreen"),
    endpoint: "categories",
  },
  planner: {
    load: () => import("@/planner/PlannerScreen"),
    endpoint: "planner",
  },
  investments: {
    load: () => import("@/investments/InvestmentsScreen"),
    endpoint: "investments",
  },
  people: {
    load: () => import("@/people/PeopleScreen"),
    endpoint: "people",
  },
  chat: {
    load: () => import("@/chat/ChatScreen"),
    endpoint: "threads",
  },
  inbox: {
    load: () => import("@/inbox/InboxScreen"),
    endpoint: "inbox",
  },
  import: {
    load: () => import("@/import/ImportScreen"),
  },
  settings: {
    load: () => import("@/settings/SettingsScreen"),
    endpoint: "settings",
  },
  traces: {
    load: () => import("@/traces/TracesScreen"),
    endpoint: "traces",
  },
  admin: {
    load: () => import("@/admin/AdminScreen"),
  },
};

const loadedChunks = new Set<string>();

export function prefetchRoute(tabId: TabId): void {
  const entry = ROUTE_PREFETCHERS[tabId];
  if (!entry) return;
  if (entry.load && !loadedChunks.has(tabId)) {
    loadedChunks.add(tabId);
    entry.load().catch(() => {
      loadedChunks.delete(tabId);
    });
  }
  if (entry.endpoint) {
    void prefetchApi(entry.endpoint);
  }
}
