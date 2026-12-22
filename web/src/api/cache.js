import { useCallback, useEffect, useRef, useState } from "react";

export const DEFAULT_TTL_MS = 30_000;

const ENTRY_TAGS = [
  "home",
  "entries",
  "dashboard",
  "categories",
  "planner",
  "merchants",
  "investments",
  "people",
  "inbox",
];

const INVALIDATION_MAP = {
  entries: ENTRY_TAGS,
  message: ENTRY_TAGS,
  voice: ENTRY_TAGS,
  screenshot: ENTRY_TAGS,
  import: ENTRY_TAGS,
  restore: ENTRY_TAGS,
  confirm: ENTRY_TAGS,
  pending: ENTRY_TAGS,
  runs: ENTRY_TAGS,
  categories: ["categories", "catrules", "home", "dashboard", "entries"],
  catrules: ["categories", "catrules", "home", "dashboard", "entries"],
  memories: ["memories", "merchants", "categories", "home", "entries"],
  merchants: ["merchants", "home", "entries", "dashboard", "categories"],
  planner: ["planner", "home", "dashboard"],
  goals: ["planner", "home", "dashboard"],
  paths: ["planner", "home", "dashboard"],
  plans: ["planner", "home", "dashboard"],
  split: ["planner", "home", "dashboard"],
  allocations: ["planner", "home", "dashboard"],
  investments: ["investments", "home", "dashboard"],
  trades: ["investments", "home", "dashboard"],
  valuations: ["investments", "home", "dashboard"],
  chat: ["chat", "threads", "inbox"],
  threads: ["chat", "threads", "inbox"],
  inbox: ["inbox", "home", "planner", "chat", "dashboard"],
  proposals: ["inbox", "home", "planner", "chat", "dashboard"],
  agent: ["inbox", "home", "planner", "chat", "dashboard"],
  settings: ["settings", "home", "entries", "dashboard", "planner", "categories"],
  accounts: ["settings", "home", "entries", "dashboard", "planner", "categories"],
  people: ["people", "friends", "home", "entries"],
  friends: ["people", "friends", "home", "entries"],
  lessons: ["learned", "categories", "settings", "home"],
  notes: ["learned", "settings", "home"],
};

const cache = new Map();
const inflight = new Map();
const subscribers = new Map();
let cacheGeneration = 0;
let defaultFetcher = null;

export function normalizeEndpoint(path) {
  return String(path || "").replace(/^\/?(?:api\/)?/, "");
}

function baseSegment(endpoint) {
  return normalizeEndpoint(endpoint).split("?")[0];
}

export function setCacheFetcher(fn) {
  defaultFetcher = typeof fn === "function" ? fn : null;
}

export function getCached(endpoint) {
  const key = normalizeEndpoint(endpoint);
  return cache.get(key) || null;
}

function notifyKey(key, reason) {
  const set = subscribers.get(key);
  if (!set) return;
  for (const fn of set) {
    fn(reason);
  }
}

export function setCached(endpoint, data, etag = "") {
  const key = normalizeEndpoint(endpoint);
  const existing = cache.get(key);
  cache.set(key, {
    data,
    etag: etag || existing?.etag || "",
    fetchedAt: Date.now(),
  });
  notifyKey(key, "set");
}

export function subscribeKey(endpoint, fn) {
  const key = normalizeEndpoint(endpoint);
  let set = subscribers.get(key);
  if (!set) {
    set = new Set();
    subscribers.set(key, set);
  }
  set.add(fn);
  return () => {
    set.delete(fn);
    if (set.size === 0) subscribers.delete(key);
  };
}

export function clearApiCache() {
  cacheGeneration += 1;
  cache.clear();
  inflight.clear();
  for (const set of subscribers.values()) {
    for (const fn of set) {
      fn("clear");
    }
  }
}

export function invalidationTagsFor(endpoint) {
  const base = baseSegment(endpoint);
  if (base === "dashboard/prefs") return [];
  if (base === "pool/start") return ENTRY_TAGS;
  const head = base.split("/")[0];
  return INVALIDATION_MAP[head] || ["*"];
}

function endpointMatchesTags(endpoint, tags) {
  if (!tags || tags.length === 0) return false;
  if (tags.includes("*")) return true;
  const base = baseSegment(endpoint);
  return tags.some((tag) => base === tag || base.startsWith(`${tag}/`));
}

export function dataChangedMatches(event, prefixes) {
  const tags = event?.detail?.tags;
  if (!Array.isArray(tags)) return true;
  if (tags.includes("*")) return true;
  return tags.some((tag) => prefixes.includes(tag));
}

export function invalidateForMutation(endpoint) {
  const tags = invalidationTagsFor(endpoint);
  if (tags.length === 0) return [];
  for (const [key, entry] of cache.entries()) {
    if (endpointMatchesTags(key, tags)) {
      cache.set(key, { ...entry, fetchedAt: 0 });
    }
  }
  for (const key of subscribers.keys()) {
    if (endpointMatchesTags(key, tags)) {
      notifyKey(key, "invalidate");
    }
  }
  return tags;
}

export function fetchCached(endpoint, fetcher, { force = false, ttlMs = DEFAULT_TTL_MS } = {}) {
  const key = normalizeEndpoint(endpoint);
  const entry = cache.get(key);
  const isFresh = Boolean(entry && Date.now() - entry.fetchedAt <= ttlMs);
  if (!force && isFresh) {
    return Promise.resolve(entry.data);
  }
  const existingFlight = inflight.get(key);
  if (existingFlight) {
    return existingFlight;
  }

  const gen = cacheGeneration;
  const condHeaders = entry?.etag ? { "If-None-Match": entry.etag } : {};
  const promise = Promise.resolve()
    .then(() => fetcher(condHeaders))
    .then((res) => {
      if (res?.notModified) {
        if (gen === cacheGeneration && entry) {
          cache.set(key, { ...entry, fetchedAt: Date.now() });
          return entry.data;
        }
        return entry?.data;
      }
      if (gen === cacheGeneration) {
        cache.set(key, {
          data: res.data,
          etag: res.etag || "",
          fetchedAt: Date.now(),
        });
        notifyKey(key, "set");
      }
      return res.data;
    })
    .finally(() => {
      if (inflight.get(key) === promise) {
        inflight.delete(key);
      }
    });

  inflight.set(key, promise);
  return promise;
}

export function useApiQuery(endpoint, { enabled = true, ttlMs = DEFAULT_TTL_MS } = {}) {
  const key = normalizeEndpoint(endpoint);
  const initialEntry = enabled && key ? getCached(key) : null;
  const [data, setData] = useState(initialEntry ? initialEntry.data : undefined);
  const [loading, setLoading] = useState(Boolean(enabled && key && !initialEntry));
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const keyRef = useRef(key);
  keyRef.current = key;

  const runFetch = useCallback(
    async (force = false) => {
      const target = keyRef.current;
      if (!enabled || !target || !defaultFetcher) return undefined;
      const cached = getCached(target);
      if (cached) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      try {
        const result = await defaultFetcher(target, { force, ttlMs });
        if (keyRef.current === target) {
          setData(result);
        }
        return result;
      } catch (err) {
        if (keyRef.current === target) {
          setError(err);
        }
        return undefined;
      } finally {
        if (keyRef.current === target) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [enabled, ttlMs],
  );

  useEffect(() => {
    if (!enabled || !key) return undefined;
    const cached = getCached(key);
    if (cached) {
      setData(cached.data);
      setLoading(false);
      if (Date.now() - cached.fetchedAt > ttlMs) {
        runFetch(true);
      }
    } else {
      setData(undefined);
      runFetch(false);
    }
    return subscribeKey(key, (reason) => {
      if (reason === "set") {
        const next = getCached(key);
        if (next) {
          setData(next.data);
          setLoading(false);
        }
      } else if (reason === "clear") {
        setData(undefined);
        setLoading(false);
      } else if (reason === "invalidate") {
        runFetch(true);
      }
    });
  }, [enabled, key, ttlMs, runFetch]);

  const reload = useCallback(() => runFetch(true), [runFetch]);
  const mutate = useCallback((updater) => {
    setData((prev) => {
      const next = typeof updater === "function" ? updater(prev) : updater;
      if (keyRef.current) setCached(keyRef.current, next);
      return next;
    });
  }, []);

  return { data, loading, refreshing, error, reload, mutate };
}
