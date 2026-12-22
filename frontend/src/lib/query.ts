import { QueryCache, QueryClient, useQuery, type Query, type QueryKey, type UseQueryOptions } from "@tanstack/react-query";
import { createSyncStoragePersister } from "@tanstack/query-sync-storage-persister";
import type { PersistQueryClientOptions } from "@tanstack/react-query-persist-client";
import { ApiError } from "./api";
import { ServerName } from "./deployment";
import { runInScope, scopedQuery, useScope } from "./scope";

/* ---------------------------------------------------------------------------------------------
 * Errors
 * ------------------------------------------------------------------------------------------- */

/** fetch() rejected without a response: offline, DNS, the Mac asleep… ("Failed to fetch", "Load failed", "NetworkError…"). */
export function isNetworkError(e: unknown): boolean {
  return e instanceof TypeError || (e instanceof Error && /failed to fetch|load failed|networkerror|network request failed/i.test(e.message));
}
export const isNotFound = (e: unknown): boolean => e instanceof ApiError && e.status === 404;
export const isOffline = (): boolean => typeof navigator !== "undefined" && navigator.onLine === false;

/** Error → the one-line, human message pages show. Never raw transport text ("Failed to fetch"). */
export const errorText = (e: unknown): string | null => {
  if (e == null) return null;
  if (isNetworkError(e)) {
    return isOffline() ? "You're offline. Anything you've opened recently still works."
      : `${ServerName()} can't be reached right now. It'll catch up when it's back.`;
  }
  if (e instanceof ApiError) {
    if (e.status === 404) return "It may have been deleted or merged.";
    if (e.status === 401) return "You're signed out.";
    if (e.status >= 500) return `${ServerName()} hit a snag. Try again in a moment.`;
  }
  return e instanceof Error ? e.message || String(e) : String(e);
};

/** Retry once for transient failures; never for 4xx (a missing item won't appear on retry). */
export function shouldRetry(count: number, e: unknown): boolean {
  if (e instanceof ApiError && e.status >= 400 && e.status < 500) return false;
  return count < 1;
}

/* ---------------------------------------------------------------------------------------------
 * Client
 * ------------------------------------------------------------------------------------------- */

/** One client for the whole app. Defaults suit a personal library: data is fresh for 30s, one retry (none for 4xx),
 *  and coming back to the tab refetches anything stale. Queries run even when the browser says it's offline
 *  ("offlineFirst"), so a cached answer or a clear error shows instead of an endless skeleton. */
export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    // Signed out (e.g. another device revoked this session): drop everything kept for offline reading.
    onError: (e) => { if (e instanceof ApiError && e.status === 401) clearPersisted(); },
  }),
  defaultOptions: {
    queries: { staleTime: 30_000, gcTime: 24 * 60 * 60_000, retry: shouldRetry, refetchOnWindowFocus: true, networkMode: "offlineFirst" },
    mutations: { retry: 0, networkMode: "offlineFirst" },
  },
});

/**
 * The canonical data hook for new code: a cached, deduplicated query.
 *
 *   const topics = useApi(["topics"], () => api.topics());
 *   topics.data / topics.isPending / topics.error / topics.refetch()
 *
 * Use a stable, descriptive key (e.g. ["reel", id]); the same key anywhere in the app shares one cache entry.
 * Scoped data (roots in `SCOPED_ROOTS`: today, topics, stats, search…) is cached per library scope: the key gets
 * `{ scope }` appended and the request carries `?scope=` (lib/scope.ts). End a key with `{ scope: "all" }` to pin it.
 */
export function useApi<T>(key: QueryKey, fn: () => Promise<T>,
  opts?: Omit<UseQueryOptions<T, Error, T, QueryKey>, "queryKey" | "queryFn">) {
  const current = useScope();
  const q = scopedQuery(key, current);
  return useQuery<T, Error, T, QueryKey>({ queryKey: q.key, queryFn: () => runInScope(q.scope, fn), ...opts });
}

/* ---------------------------------------------------------------------------------------------
 * Offline reading: recently viewed data is kept in localStorage and restored on the next launch, so Today, Browse
 * and recently opened saves render with no connection. Only the keys below are kept, and only the most recent saves.
 * ------------------------------------------------------------------------------------------- */

const PERSIST_KEY = "scrollback.query-cache.v1";
/** First query-key segments worth keeping offline. */
const PERSIST_ROOTS = new Set(["me", "vaults", "today", "paged", "reel", "related", "topics", "topic", "collections", "sources", "creators",
  "tags", "techniques", "timeline", "digests", "conversations", "creator"]);
const MAX_REELS = 40;
const MAX_PAGED = 8;

function recent(root: string, n: number): Set<Query> {
  const qs = queryClient.getQueryCache().findAll({ queryKey: [root], predicate: (q) => q.state.status === "success" && !q.meta?.ahead }); // fetched ahead (lib/ahead.ts) but never opened: not worth the space
  return new Set(qs.sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt).slice(0, n));
}

export const persistOptions: Omit<PersistQueryClientOptions, "queryClient"> = {
  persister: createSyncStoragePersister({
    storage: typeof window !== "undefined" ? safeStorage() : undefined,
    key: PERSIST_KEY,
    throttleTime: 2000,
  }),
  maxAge: 7 * 24 * 60 * 60_000,
  buster: "2", // 2: keys carry the library scope (members & vaults)
  dehydrateOptions: {
    shouldDehydrateQuery: (() => {
      // Recomputed at most once per dehydrate pass (they run back to back for every query).
      let at = 0, keep: Set<Query> = new Set();
      return (q: Query) => {
        if (q.state.status !== "success") return false;
        const root = String(q.queryKey[0]);
        if (!PERSIST_ROOTS.has(root)) return false;
        if (root !== "reel" && root !== "related" && root !== "paged" && root !== "creator") return true;
        if (Date.now() - at > 500) { at = Date.now(); keep = new Set([...recent("reel", MAX_REELS), ...recent("related", MAX_REELS), ...recent("paged", MAX_PAGED), ...recent("creator", MAX_PAGED)]); }
        return keep.has(q);
      };
    })(),
  },
};

/** localStorage that never throws (private mode, quota) — a full quota just means nothing new is kept. */
function safeStorage(): Storage | undefined {
  try {
    const s = window.localStorage;
    return {
      get length() { return s.length; },
      clear: () => { try { s.clear(); } catch { /* */ } },
      key: (i: number) => { try { return s.key(i); } catch { return null; } },
      getItem: (k: string) => { try { return s.getItem(k); } catch { return null; } },
      removeItem: (k: string) => { try { s.removeItem(k); } catch { /* */ } },
      setItem: (k: string, v: string) => { try { s.setItem(k, v); } catch { /* quota: keep the previous snapshot */ } },
    };
  } catch { return undefined; }
}

/** Forget the offline copy (sign-out). */
export function clearPersisted() {
  try { localStorage.removeItem(PERSIST_KEY); } catch { /* */ }
}
