import { prefetchApi } from "../api/api.js";

const ROUTE_PREFETCHERS = {
  home: { endpoint: "home" },
  entries: {
    load: () => import("../entries/EntriesScreen.jsx"),
    endpoint: "entries",
  },
  charts: {
    load: () => import("../charts/ChartsScreen.jsx"),
    endpoint: "dashboard",
  },
  categories: {
    load: () => import("../categories/CategoriesScreen.jsx"),
    endpoint: "categories",
  },
  planner: {
    load: () => import("../planner/PlannerScreen.jsx"),
    endpoint: "planner",
  },
  investments: {
    load: () => import("../investments/InvestmentsScreen.jsx"),
    endpoint: "investments",
  },
  people: {
    load: () => import("../people/PeopleScreen.jsx"),
    endpoint: "people",
  },
  chat: {
    load: () => import("../chat/ChatScreen.jsx"),
    endpoint: "threads",
  },
  inbox: {
    load: () => import("../inbox/InboxScreen.jsx"),
    endpoint: "inbox",
  },
  import: {
    load: () => import("../import/ImportScreen.jsx"),
  },
  settings: {
    load: () => import("../settings/SettingsScreen.jsx"),
    endpoint: "settings",
  },
  traces: {
    load: () => import("../traces/TracesScreen.jsx"),
    endpoint: "traces",
  },
  admin: {
    load: () => import("../admin/AdminScreen.jsx"),
  },
};

const loadedChunks = new Set();

export function prefetchRoute(tabId) {
  const entry = ROUTE_PREFETCHERS[tabId];
  if (!entry) return;
  if (entry.load && !loadedChunks.has(tabId)) {
    loadedChunks.add(tabId);
    entry.load().catch(() => {
      loadedChunks.delete(tabId);
    });
  }
  if (entry.endpoint) {
    prefetchApi(entry.endpoint);
  }
}
