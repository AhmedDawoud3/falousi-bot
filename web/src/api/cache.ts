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

const INVALIDATION_MAP: Record<string, string[]> = {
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

export interface CacheEntry<T = unknown> {
  data: T;
  etag: string;
  fetchedAt: number;
}

export type CacheNotifyReason = "set" | "clear" | "invalidate";
export type CacheSubscriber = (reason: CacheNotifyReason) => void;
export type CacheFetchResult<T = unknown> =
  | { notModified: true; data?: undefined; etag?: undefined }
  | { notModified?: false; data: T; etag?: string };
type DefaultFetcher = (
  path: string,
  opts?: { force?: boolean; ttlMs?: number },
) => Promise<unknown>;

const cache = new Map<string, CacheEntry>();
const inflight = new Map<string, Promise<unknown>>();
const subscribers = new Map<string, Set<CacheSubscriber>>();
let cacheGeneration = 0;
let defaultFetcher: DefaultFetcher | null = null;

export function normalizeEndpoint(path: string): string {
  return String(path || "").replace(/^\/?(?:api\/)?/, "");
}

function baseSegment(endpoint: string): string {
  return normalizeEndpoint(endpoint).split("?")[0];
}

export function setCacheFetcher(fn: DefaultFetcher | null): void {
  defaultFetcher = typeof fn === "function" ? fn : null;
}

// biome-ignore lint/suspicious/noExplicitAny: callers specify expected response shape or read dynamically
export function getCached<T = any>(endpoint: string): CacheEntry<T> | null {
  const key = normalizeEndpoint(endpoint);
  return (cache.get(key) as CacheEntry<T> | undefined) || null;
}

function notifyKey(key: string, reason: CacheNotifyReason): void {
  const set = subscribers.get(key);
  if (!set) return;
  for (const fn of set) {
    fn(reason);
  }
}

export function setCached<T = unknown>(endpoint: string, data: T, etag = ""): void {
  const key = normalizeEndpoint(endpoint);
  const existing = cache.get(key);
  cache.set(key, {
    data,
    etag: etag || existing?.etag || "",
    fetchedAt: Date.now(),
  });
  notifyKey(key, "set");
}

export function subscribeKey(endpoint: string, fn: CacheSubscriber): () => void {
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

export function clearApiCache(): void {
  cacheGeneration += 1;
  cache.clear();
  inflight.clear();
  for (const set of subscribers.values()) {
    for (const fn of set) {
      fn("clear");
    }
  }
}

export function invalidationTagsFor(endpoint: string): string[] {
  const base = baseSegment(endpoint);
  if (base === "dashboard/prefs") return [];
  if (base === "pool/start") return ENTRY_TAGS;
  const head = base.split("/")[0];
  return INVALIDATION_MAP[head] || ["*"];
}

function endpointMatchesTags(endpoint: string, tags: string[]): boolean {
  if (!tags || tags.length === 0) return false;
  if (tags.includes("*")) return true;
  const base = baseSegment(endpoint);
  return tags.some((tag) => base === tag || base.startsWith(`${tag}/`));
}

export function dataChangedMatches(
  event: Event | { detail?: { tags?: string[] } } | null | undefined,
  prefixes: string[],
): boolean {
  const tags = (event as { detail?: { tags?: string[] } } | null | undefined)?.detail?.tags;
  if (!Array.isArray(tags)) return true;
  if (tags.includes("*")) return true;
  return tags.some((tag) => prefixes.includes(tag));
}

export function invalidateForMutation(endpoint: string): string[] {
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

export function fetchCached<T = unknown>(
  endpoint: string,
  fetcher: (condHeaders: Record<string, string>) => Promise<CacheFetchResult<T>>,
  { force = false, ttlMs = DEFAULT_TTL_MS }: { force?: boolean; ttlMs?: number } = {},
): Promise<T> {
  const key = normalizeEndpoint(endpoint);
  const entry = cache.get(key) as CacheEntry<T> | undefined;
  const isFresh = Boolean(entry && Date.now() - entry.fetchedAt <= ttlMs);
  if (!force && isFresh && entry) {
    return Promise.resolve(entry.data);
  }
  const existingFlight = inflight.get(key) as Promise<T> | undefined;
  if (existingFlight) {
    return existingFlight;
  }

  const gen = cacheGeneration;
  const condHeaders: Record<string, string> = entry?.etag ? { "If-None-Match": entry.etag } : {};
  const promise = Promise.resolve()
    .then(() => fetcher(condHeaders))
    .then((res) => {
      if (res?.notModified) {
        if (gen === cacheGeneration && entry) {
          cache.set(key, { ...entry, fetchedAt: Date.now() });
          return entry.data;
        }
        return entry?.data as T;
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

// biome-ignore lint/suspicious/noExplicitAny: dynamic API payloads across screens
export function useApiQuery<T = any>(
  endpoint: string,
  { enabled = true, ttlMs = DEFAULT_TTL_MS }: { enabled?: boolean; ttlMs?: number } = {},
) {
  const key = normalizeEndpoint(endpoint);
  const initialEntry = enabled && key ? getCached<T>(key) : null;
  const [data, setData] = useState<T | undefined>(initialEntry ? initialEntry.data : undefined);
  const [loading, setLoading] = useState<boolean>(Boolean(enabled && key && !initialEntry));
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<unknown>(null);
  const keyRef = useRef(key);
  keyRef.current = key;

  const runFetch = useCallback(
    async (force = false): Promise<T | undefined> => {
      const target = keyRef.current;
      if (!enabled || !target || !defaultFetcher) return undefined;
      const cached = getCached<T>(target);
      if (cached) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      try {
        const result = (await defaultFetcher(target, { force, ttlMs })) as T;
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
    const cached = getCached<T>(key);
    if (cached) {
      setData(cached.data);
      setLoading(false);
      if (Date.now() - cached.fetchedAt > ttlMs) {
        void runFetch(true);
      }
    } else {
      setData(undefined);
      void runFetch(false);
    }
    return subscribeKey(key, (reason) => {
      if (reason === "set") {
        const next = getCached<T>(key);
        if (next) {
          setData(next.data);
          setLoading(false);
        }
      } else if (reason === "clear") {
        setData(undefined);
        setLoading(false);
      } else if (reason === "invalidate") {
        void runFetch(true);
      }
    });
  }, [enabled, key, ttlMs, runFetch]);

  const reload = useCallback(() => runFetch(true), [runFetch]);
  const mutate = useCallback((updater: T | ((prev: T | undefined) => T)) => {
    setData((prev) => {
      const next =
        typeof updater === "function" ? (updater as (p: T | undefined) => T)(prev) : updater;
      if (keyRef.current) setCached(keyRef.current, next);
      return next;
    });
  }, []);

  return { data, loading, refreshing, error, reload, mutate };
}
