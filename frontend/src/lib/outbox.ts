/**
 * Shares waiting on the phone while the Mac is unreachable.
 *
 * The queue itself is a Workbox background-sync `Queue` that lives in the service worker (src/sw.ts):
 * it stores the share POSTs in IndexedDB and replays them on the browser's `sync` event — even with
 * the app closed. The page never touches that storage directly; it talks to the worker with the small
 * message protocol below (add / count / replay), and the worker announces changes and drops.
 *
 * This module holds the logic both sides share, kept free of Workbox imports so it is easy to test.
 */
import { fallbackType } from "./files";

/** `vaults`: the vault ids picked when saving (absent: the server puts it in the personal vault). */
export type Pending = { id?: number; text?: string; note?: string; file?: Blob; filename?: string; created_at?: number; vaults?: number[] };

/** Server unreachable (Mac asleep, tunnel down, offline) — keep the share and try later. */
export function isUnreachable(status: number): boolean {
  return status === 0 || status === 408 || status === 429 || status >= 500;
}

/** Same share → same key, so a share is never queued (and so never saved) twice. */
export function shareKey(p: Pending): string {
  if (p.file) return `file:${p.filename || ""}:${p.file.size}:${p.note || ""}`;
  return `link:${(p.text || "").trim()}`;
}

export function shareLabel(p: Pending): string {
  return p.file ? p.filename || "file" : (p.text || "").slice(0, 40);
}

/** The exact request the app makes for this share (see api.share / api.upload). */
export function pendingToRequest(p: Pending, base = (globalThis as any).location?.origin ?? "http://localhost"): Request {
  if (p.file) {
    const fd = new FormData();
    fd.append("file", new File([p.file], p.filename || "shared.jpg", { type: p.file.type || fallbackType(p.filename) }));
    if (p.note) fd.append("note", p.note);
    p.vaults?.forEach((v) => fd.append("vaults", String(v)));
    return new Request(new URL("/api/reels/upload", base), { method: "POST", body: fd, credentials: "include" });
  }
  return new Request(new URL("/api/reels", base), {
    method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: p.text, note: p.note, ...(p.vaults?.length ? { vaults: p.vaults } : {}) }),
  });
}

/** Run calls one at a time — across tabs and the service worker when Web Locks exist, else within this context. */
export function serialized<T>(fn: () => Promise<T>): () => Promise<T> {
  let chain: Promise<unknown> = Promise.resolve();
  return () => {
    const locks = (globalThis as any).navigator?.locks;
    if (locks?.request) return locks.request("reel-memory-outbox", fn) as Promise<T>;
    const run = chain.then(fn, fn);
    chain = run.catch(() => undefined);
    return run;
  };
}

// ---------------------------------------------------------------------------------------------
// Service-worker side: a thin wrapper around the Workbox Queue (dedupe, replay rules, migration).
// ---------------------------------------------------------------------------------------------

export type ShareMeta = { key: string; label: string };
export type QueueEntry = { request: Request; timestamp?: number; metadata?: object };
/** The subset of workbox-background-sync's `Queue` we use. */
export interface QueueLike {
  pushRequest(e: QueueEntry): Promise<void>;
  unshiftRequest(e: QueueEntry): Promise<void>;
  shiftRequest(): Promise<QueueEntry | undefined>;
  getAll(): Promise<QueueEntry[]>;
  size(): Promise<number>;
}

export type Stalled = "offline" | "signed-out" | null;
export class StillOffline extends Error {
  constructor() { super("Mac unreachable — shares stay queued"); }
}

async function errorDetail(r: Response): Promise<string> {
  try { const b = await r.clone().json(); if (typeof b.detail === "string") return b.detail; } catch { /* html error page */ }
  return r.statusText || `HTTP ${r.status}`;
}

/**
 * Send everything queued, oldest first. Delivered and permanently rejected shares leave the queue;
 * the first one that can't be delivered yet goes back to the front and replay stops there.
 */
export async function drainQueue(q: QueueLike, send: (r: Request) => Promise<Response>,
  onDrop?: (label: string, reason: string) => void): Promise<{ sent: number; stalled: Stalled }> {
  let sent = 0;
  let entry: QueueEntry | undefined;
  while ((entry = await q.shiftRequest())) {
    let r: Response;
    try {
      r = await send(entry.request.clone());
    } catch {
      await q.unshiftRequest(entry);
      return { sent, stalled: "offline" };
    }
    if (r.ok) { sent++; continue; }
    if (r.status === 401) { await q.unshiftRequest(entry); return { sent, stalled: "signed-out" }; } // try after sign-in
    if (isUnreachable(r.status)) { await q.unshiftRequest(entry); return { sent, stalled: "offline" }; }
    // e.g. 422 not a link — retrying won't help
    onDrop?.((entry.metadata as ShareMeta | undefined)?.label || "share", await errorDetail(r));
  }
  return { sent, stalled: null };
}

export function shareQueue(q: QueueLike, send: (r: Request) => Promise<Response> = (r) => fetch(r),
  onDrop?: (label: string, reason: string) => void) {
  const keys = async () => new Set((await q.getAll()).map((e) => (e.metadata as ShareMeta | undefined)?.key));
  return {
    /** Queue a share unless the same one is already waiting. Returns false for a duplicate. */
    async add(p: Pending): Promise<boolean> {
      const key = shareKey(p);
      if ((await keys()).has(key)) return false;
      const meta: ShareMeta = { key, label: shareLabel(p) };
      await q.pushRequest({ request: pendingToRequest(p), metadata: meta, ...(p.created_at ? { timestamp: p.created_at } : {}) });
      return true;
    },
    count: () => q.size(), // cheap: doesn't read the (possibly large) bodies
    replay: serialized(() => drainQueue(q, send, onDrop)),
  };
}

/** The pre-Workbox outbox (IndexedDB `reel-memory` / `outbox`): read once, moved into the queue, then emptied. */
export interface LegacyOutbox { all(): Promise<Pending[]>; clear(): Promise<void> }

export async function migrateLegacy(legacy: LegacyOutbox, add: (p: Pending) => Promise<unknown>): Promise<number> {
  const items = await legacy.all();
  if (!items.length) return 0;
  for (const p of items) await add(p); // add() dedupes, so a re-run after an interruption is safe
  await legacy.clear();
  return items.length;
}

const LEGACY_DB = "reel-memory"; // the app's old name — shares saved by older versions are still in here
const LEGACY_STORE = "outbox";

function openLegacy(): Promise<IDBDatabase | null> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(LEGACY_DB);
    // No old database on this device: don't create one.
    req.onupgradeneeded = () => req.transaction?.abort();
    req.onsuccess = () => {
      const db = req.result;
      if (db.objectStoreNames.contains(LEGACY_STORE)) resolve(db);
      else { db.close(); resolve(null); }
    };
    req.onerror = () => (req.error?.name === "AbortError" ? resolve(null) : reject(req.error));
  });
}

function legacyTx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>, empty: T): Promise<T> {
  return openLegacy().then((db) => db ? new Promise<T>((resolve, reject) => {
    const r = fn(db.transaction(LEGACY_STORE, mode).objectStore(LEGACY_STORE));
    r.onsuccess = () => { db.close(); resolve(r.result); };
    r.onerror = () => { db.close(); reject(r.error); };
  }) : empty);
}

export const legacyIdbOutbox: LegacyOutbox = {
  all: () => legacyTx("readonly", (s) => s.getAll() as IDBRequest<Pending[]>, [] as Pending[]),
  clear: async () => { await legacyTx("readwrite", (s) => s.clear(), undefined); },
};

// ---------------------------------------------------------------------------------------------
// Page side: talk to the worker.
// ---------------------------------------------------------------------------------------------

export type OutboxRequest =
  | { type: "outbox:add"; item: Pending }
  | { type: "outbox:count" }
  | { type: "outbox:replay" };
export type OutboxEvent = { type: "outbox:changed" } | { type: "outbox:dropped"; message: string };

export const dropMessage = (label: string, why: string) => `A saved share couldn't be added (${label}): ${why}`;

/** The active service worker, or null when there is none (no support, or not registered yet). */
async function activeWorker(wait = 3000): Promise<ServiceWorker | null> {
  const sw = (globalThis as any).navigator?.serviceWorker as ServiceWorkerContainer | undefined;
  if (!sw) return null;
  // `ready` never resolves without a registration, so don't wait on it forever.
  const reg = await Promise.race([sw.ready, new Promise<null>((r) => setTimeout(() => r(null), wait))]);
  return reg?.active ?? null;
}

export async function askWorker<T>(msg: OutboxRequest, timeout: number, worker?: { postMessage: ServiceWorker["postMessage"] } | null): Promise<T> {
  const w = worker === undefined ? await activeWorker() : worker;
  if (!w) throw new Error("This browser can't keep shares offline");
  const ch = new MessageChannel();
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => { ch.port1.close(); reject(new Error("The app's background worker didn't answer")); }, timeout);
    ch.port1.onmessage = (e) => {
      clearTimeout(t); ch.port1.close();
      if (e.data?.error) reject(new Error(e.data.error)); else resolve(e.data?.result as T);
    };
    w.postMessage(msg, [ch.port2]);
  });
}

/** Keep a share on the phone; the worker sends it when the Mac is back (Background Sync, or on next app start). */
export const outboxAdd = (p: Pending) => askWorker<boolean>({ type: "outbox:add", item: p }, 8_000);
/** How many shares are waiting. 0 when there is no worker (nothing can be waiting then). */
export const outboxCount = () => askWorker<number>({ type: "outbox:count" }, 10_000).catch(() => 0);
/** Try to send everything now (fallback for browsers without Background Sync). Returns how many were sent. */
export const outboxReplay = () => askWorker<number>({ type: "outbox:replay" }, 5 * 60_000).catch(() => 0);

export function onOutboxEvent(cb: (e: OutboxEvent) => void): () => void {
  const sw = (globalThis as any).navigator?.serviceWorker as ServiceWorkerContainer | undefined;
  if (!sw) return () => {};
  const on = (e: MessageEvent) => { if (typeof e.data?.type === "string" && e.data.type.startsWith("outbox:")) cb(e.data); };
  sw.addEventListener("message", on);
  return () => sw.removeEventListener("message", on);
}
