/**
 * The library scope ("shared context"): which vaults the lists, search, Ask, Today, Browse, stats and digests look at.
 *
 *   "all"         every vault you're in (the default, and the only scope a single-person install ever has)
 *   "personal"    only your personal vault
 *   "vault:<id>"  one shared vault
 *
 * The scope is chosen per device (localStorage) with the scope switcher, and reaches the server as `?scope=` on every
 * scoped GET (see `SCOPED_PATHS`). It reaches the cache through the query key: `useApi` / `usePaged` append
 * `{ scope }` to keys whose root is in `SCOPED_ROOTS`, so data fetched for one scope is never shown in another.
 * The queryFn runs inside `runInScope(scope, …)`, so the `?scope=` it sends always matches its key (not whatever the
 * switcher says by the time a background refetch happens).
 */
import { useSyncExternalStore } from "react";

export type ScopeId = "all" | "personal" | `vault:${number}`;

export const ALL: ScopeId = "all";
export const SCOPE_KEY = "scrollback.scope.v1";

export function parseScope(s: string | null | undefined): ScopeId {
  const v = (s ?? "").trim().toLowerCase();
  if (v === "personal") return "personal";
  const m = /^vault:(\d+)$/.exec(v);
  if (m && Number(m[1]) > 0) return `vault:${Number(m[1])}`;
  return "all";
}

export const vaultScope = (id: number): ScopeId => `vault:${id}`;

/** The vault a scope points at: the shared vault's id, the personal vault's id for "personal", null for "all". */
export function scopeVaultId(scope: ScopeId, personalVaultId?: number | null): number | null {
  if (scope === "personal") return personalVaultId ?? null;
  const m = /^vault:(\d+)$/.exec(scope);
  return m ? Number(m[1]) : null;
}

/** Keep a stored scope only while it still makes sense for this user: a vault they left (or that was deleted) and
 *  a one-vault install both fall back to "all". */
export function reconcileScope(scope: ScopeId, vaults: { id: number; kind: string }[] | null | undefined): ScopeId {
  if (!vaults) return scope;
  if (!vaults.some((v) => v.kind === "shared")) return "all";
  if (scope === "all" || scope === "personal") return scope;
  const id = scopeVaultId(scope);
  const v = vaults.find((x) => x.id === id);
  if (!v) return "all";
  return v.kind === "personal" ? "personal" : scope;
}

/* ---------------------------------------------------------------------------------------------
 * Requests
 * ------------------------------------------------------------------------------------------- */

/** GET endpoints that take `?scope=` (docs/design/vaults.md › Scopes). Everything else ignores the scope. */
export const SCOPED_PATHS: RegExp[] = [
  /^\/api\/reels$/, /^\/api\/reels\/\d+\/related$/, /^\/api\/search$/, /^\/api\/today$/, /^\/api\/topics$/,
  /^\/api\/topics\/\d+$/, /^\/api\/tags$/, /^\/api\/sources$/, /^\/api\/creators$/, /^\/api\/techniques$/,
  /^\/api\/timeline$/, /^\/api\/resurface$/, /^\/api\/stats$/, /^\/api\/digests$/, /^\/api\/export\.zip$/,
  /^\/api\/graph$/, /^\/api\/themes$/, /^\/api\/themes\/\d+$/,
  /^\/api\/graph$/, /^\/api\/themes$/, /^\/api\/themes\/\d+$/,
];

export function isScopedPath(pathname: string): boolean {
  return SCOPED_PATHS.some((re) => re.test(pathname));
}

/** `/api/reels?limit=6` → `/api/reels?limit=6&scope=vault:3` for scoped GETs; anything else unchanged. A `scope`
 *  already in the URL wins. "all" is the server's default, so it's left off. Digests have no "all" (it means the
 *  personal vault there, which is also the server default). */
export function withScope(path: string, scope: ScopeId, method = "GET"): string {
  if (method.toUpperCase() !== "GET" || scope === "all") return path;
  const q = path.indexOf("?");
  const pathname = q < 0 ? path : path.slice(0, q);
  if (!isScopedPath(pathname)) return path;
  const params = new URLSearchParams(q < 0 ? "" : path.slice(q + 1));
  if (params.has("scope")) return path;
  params.set("scope", scope);
  return `${pathname}?${params.toString().replace(/%3A/gi, ":")}`;
}

/* ---------------------------------------------------------------------------------------------
 * Cache keys
 * ------------------------------------------------------------------------------------------- */

/** Query-key roots whose data depends on the scope. */
export const SCOPED_ROOTS = new Set(["today", "paged", "stats", "topics", "topic", "tags", "techniques", "sources", "creators",
  "timeline", "resurface", "related", "search", "digests", "ask", "graph", "themes", "theme"]);

export type ScopeTag = { scope: ScopeId };
const isTag = (x: unknown): x is ScopeTag => !!x && typeof x === "object" && typeof (x as ScopeTag).scope === "string";

/**
 * The key a query is actually cached under, and the scope its fetch must use.
 * - a key that already ends in `{ scope }` keeps it (e.g. App's topic hues always read "all");
 * - a key with a scoped root gets the current scope appended;
 * - any other key is left alone (scope: null — its endpoint isn't scoped).
 */
export function scopedQuery(key: readonly unknown[], current: ScopeId): { key: unknown[]; scope: ScopeId | null } {
  const last = key[key.length - 1];
  if (isTag(last)) return { key: [...key], scope: parseScope(last.scope) };
  if (SCOPED_ROOTS.has(String(key[0]))) return { key: [...key, { scope: current }], scope: current };
  return { key: [...key], scope: null };
}

/** `[…key, { scope }]` — for `setQueryData` / `getQueryData` on a scoped query. */
export const scopedKey = (key: readonly unknown[], scope: ScopeId): unknown[] => scopedQuery(key, scope).key;

/* ---------------------------------------------------------------------------------------------
 * The current scope (per device)
 * ------------------------------------------------------------------------------------------- */

function read(): ScopeId {
  try { return parseScope(localStorage.getItem(SCOPE_KEY)); } catch { return "all"; }
}

let current: ScopeId = typeof window !== "undefined" ? read() : "all";
/** Set while a queryFn runs (synchronously), so `req()` sends the scope of the key being fetched. */
let ambient: ScopeId | null = null;
const listeners = new Set<() => void>();

export function getScope(): ScopeId { return ambient ?? current; }

export function setScope(next: ScopeId): void {
  const s = parseScope(next);
  if (s === current) return;
  current = s;
  try { localStorage.setItem(SCOPE_KEY, s); } catch { /* private mode: this tab only */ }
  listeners.forEach((f) => f());
}

export function subscribeScope(f: () => void): () => void {
  listeners.add(f);
  return () => { listeners.delete(f); };
}

/** Run `fn` with `scope` as the request scope. Requests are built synchronously when an api function is called, so
 *  everything `fn` starts before its first `await` uses this scope. */
export function runInScope<T>(scope: ScopeId | null, fn: () => T): T {
  if (scope == null) return fn();
  const prev = ambient;
  ambient = scope;
  try { return fn(); } finally { ambient = prev; }
}

export function useScope(): ScopeId {
  return useSyncExternalStore(subscribeScope, () => current, () => "all");
}

// Another tab switched scope: follow it.
if (typeof window !== "undefined") {
  addEventListener("storage", (e) => {
    if (e.key !== SCOPE_KEY) return;
    const s = read();
    if (s !== current) { current = s; listeners.forEach((f) => f()); }
  });
}
