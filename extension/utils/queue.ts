/**
 * Offline / retry queue. Every save is written here first, then sent; whatever can't be sent yet (server asleep,
 * tunnel down, access token wrong, not configured) waits and is retried later — so a save is never lost because
 * Scrollback was unreachable at that moment.
 *
 * No browser APIs: storage and the actual sending are injected (see `browserQueue` in queue-browser.ts), so this runs
 * and is unit-tested in Node. Items never contain the access token — only what to save and where.
 */
import { ScrollbackError, type SaveResult } from "./api";

/** Where an item goes: chosen vault ids, the server default (`null`), or the popup's last-used set resolved at send time. */
export type VaultChoice = number[] | null | "last-used";

/** An image kept as base64 so it can be uploaded later even if the page (or the image) is gone by then. */
export type StoredImage = { data: string; type: string; filename: string };

export type QueueDraft = {
  kind: "link" | "image";
  /** The link to save, or the image's source address. */
  url: string;
  /** Link: the user's note / quoted selection. Image: "Page title — page URL", so the item links back to the page. */
  note?: string;
  vaults: VaultChoice;
  /** What the queue list and notifications call it (page title, "PDF document · paper.pdf"…). */
  title?: string;
  image?: StoredImage;
};

export type Blocked = "auth" | "setup";

export type QueueItem = QueueDraft & {
  id: string;
  createdAt: number;
  attempts: number;
  /** Not retried before this (ms since epoch) unless the flush is forced. */
  nextAttemptAt: number;
  lastError?: string;
  /** Waiting on the user, not the server: the token was refused ("auth") or the extension isn't set up ("setup"). */
  blocked?: Blocked;
};

export type Outcome =
  | { status: "sent"; result: SaveResult }
  | { status: "waiting"; reason: "offline" | Blocked; message: string }
  | { status: "dropped"; message: string };

export type FlushReport = {
  /** False when another flush held the lock (nothing was attempted). */
  ran: boolean;
  outcomes: Record<string, Outcome>;
  sent: QueueItem[];
  dropped: { item: QueueItem; message: string }[];
  remaining: QueueItem[];
};

export type Lock = { owner: string; expiresAt: number };

export type QueueStore = {
  getItems(): Promise<QueueItem[]>;
  setItems(items: QueueItem[]): Promise<void>;
  getLock(): Promise<Lock | null>;
  setLock(lock: Lock | null): Promise<void>;
};

/** Sends one item. Created once per flush so it can reuse a client / vault lookup across items. */
export type Sender = (item: QueueItem) => Promise<SaveResult>;

export const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
/** Keep stored images well under storage.local's 10 MB quota; beyond this, images wait as addresses only. */
export const MAX_STORED_IMAGE_BYTES = 6 * 1024 * 1024;
export const RETRY_BASE_MS = 60_000;
export const RETRY_MAX_MS = 30 * 60_000;
const LOCK_TTL_MS = 90_000;

/** Wait before the next try after `attempts` failures: 1, 2, 4, 8, 16, then 30 minutes. */
export function backoffMs(attempts: number): number {
  return Math.min(RETRY_BASE_MS * 2 ** Math.max(0, attempts - 1), RETRY_MAX_MS);
}

export type Verdict = {
  /** retry: keep it and try later · auth/setup: keep it until the user fixes settings · drop: this item can't ever be saved. */
  action: "retry" | Blocked | "drop";
  /** The rest of the queue would fail the same way (server down, wrong token…): stop this flush here. */
  stop: boolean;
  message: string;
};

const SERVER_DOWN = new Set([408, 429, 502, 503, 504, 520, 521, 522, 523, 524, 530]);

/** What to do with an item after a failed send. */
export function classify(e: unknown): Verdict {
  if (!(e instanceof ScrollbackError)) {
    return { action: "retry", stop: false, message: e instanceof Error && e.message ? e.message : "Something went wrong." };
  }
  const { code, status, message } = e;
  if (code === "not_configured" || code === "no_permission") return { action: "setup", stop: true, message };
  if (code === "unauthorized" || status === 401) return { action: "auth", stop: true, message };
  if (code === "unreachable") return { action: "retry", stop: true, message };
  if (status === 403) {
    // Scrollback's own 403 on a save is about this item (a vault you can only view); a bare one is a proxy/Access wall.
    return e.fromServer ? { action: "drop", stop: false, message }
      : { action: "auth", stop: true, message: "Access was refused (403). Check the access token and address." };
  }
  if (status === undefined || status >= 500 || SERVER_DOWN.has(status)) {
    // A 500 with Scrollback's own {detail} may be about this one item: try the rest. Gateway errors (502/530…),
    // 429 and bare error pages mean the server as a whole is unavailable.
    const itemSpecific = status !== undefined && !SERVER_DOWN.has(status) && e.fromServer;
    return { action: "retry", stop: !itemSpecific, message };
  }
  // 404 on the API means the address is wrong (or a proxy is in the way), not that this item is bad: wait for a fix.
  if (status === 404) return { action: "retry", stop: true, message };
  return { action: "drop", stop: false, message }; // 400/413/415/422…: the server will never take this one
}

/** Items are the same save when kind, address and destination match. */
export const sameSave = (a: QueueDraft, b: QueueDraft) =>
  a.kind === b.kind && a.url === b.url && JSON.stringify(a.vaults) === JSON.stringify(b.vaults);

/** Approximate bytes an item's stored image takes (base64 is 4/3 of the raw size). */
const imageBytes = (items: QueueItem[]) => items.reduce((n, i) => n + (i.image ? i.image.data.length * 0.75 : 0), 0);

export type QueueDeps = {
  store: QueueStore;
  /** Called at the start of each flush that runs; returns the function that sends one item. */
  sender: () => Sender | Promise<Sender>;
  now?: () => number;
  /** Identifies this background context in the storage lock. */
  owner?: string;
  newId?: () => string;
};

export function createQueue(deps: QueueDeps) {
  const { store } = deps;
  const now = deps.now ?? (() => Date.now());
  const owner = deps.owner ?? `ctx-${Math.random().toString(36).slice(2)}`;
  const newId = deps.newId ?? (() => `${now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`);

  // Every read-modify-write of the item list goes through here, so an enqueue during a flush is never lost.
  let mutating: Promise<unknown> = Promise.resolve();
  function mutate<T>(fn: (items: QueueItem[]) => Promise<{ items?: QueueItem[]; value: T }> | { items?: QueueItem[]; value: T }) {
    const run = mutating.then(async () => {
      const { items, value } = await fn(await store.getItems());
      if (items) await store.setItems(items);
      return value;
    });
    mutating = run.catch(() => {});
    return run;
  }

  /** Add a save (or merge it into an identical one that's already waiting). Returns the item that will be sent. */
  function enqueue(draft: QueueDraft): Promise<{ item: QueueItem; deduped: boolean }> {
    return mutate<{ item: QueueItem; deduped: boolean }>((items) => {
      const t = now();
      const existing = items.find((i) => sameSave(i, draft));
      if (existing) {
        const merged: QueueItem = {
          ...existing,
          note: draft.note?.trim() ? draft.note : existing.note,
          title: draft.title || existing.title,
          image: existing.image ?? draft.image,
          nextAttemptAt: t, // saved again on purpose: try it now
        };
        return { items: items.map((i) => (i.id === existing.id ? merged : i)), value: { item: merged, deduped: true } };
      }
      let image = draft.image;
      if (image && imageBytes(items) + image.data.length * 0.75 > MAX_STORED_IMAGE_BYTES) image = undefined;
      const item: QueueItem = { ...draft, image, id: newId(), createdAt: t, attempts: 0, nextAttemptAt: t };
      if (!item.image) delete item.image;
      return { items: [...items, item], value: { item, deduped: false } };
    });
  }

  const remove = (id: string) => mutate((items) => ({ items: items.filter((i) => i.id !== id), value: undefined }));
  const list = async () => order(await store.getItems());

  async function acquire(): Promise<boolean> {
    const lock = await store.getLock();
    if (lock && lock.owner !== owner && lock.expiresAt > now()) return false;
    await store.setLock({ owner, expiresAt: now() + LOCK_TTL_MS });
    return true;
  }
  async function release() {
    const lock = await store.getLock();
    if (!lock || lock.owner === owner) await store.setLock(null);
  }

  /**
   * Try to send what's waiting, oldest first. `force` ignores each item's backoff (startup, popup opened, "Send now",
   * settings saved, a new save). One flush at a time: calls made during a flush run after it, in this context; another
   * context holding a fresh storage lock makes this a no-op (`ran: false`). A stale lock (a service worker killed
   * mid-flush) expires after 90 s, and the background clears it on start.
   */
  let chain: Promise<unknown> = Promise.resolve();
  function flush(opts: { force?: boolean } = {}): Promise<FlushReport> {
    const run = chain.then(() => doFlush(!!opts.force));
    chain = run.catch(() => {});
    return run;
  }

  async function doFlush(force: boolean): Promise<FlushReport> {
    const report: FlushReport = { ran: false, outcomes: {}, sent: [], dropped: [], remaining: [] };
    if (!(await acquire())) {
      report.remaining = await list();
      return report;
    }
    report.ran = true;
    try {
      const due = (await list()).filter((i) => force || i.nextAttemptAt <= now());
      if (!due.length) return report;
      let send: Sender;
      let halt: { reason: "offline" | Blocked; message: string } | null = null;
      try {
        send = await deps.sender();
      } catch (e) {
        send = () => Promise.reject(e); // e.g. not configured: every item records it below
      }
      for (const item of due) {
        if (halt) {
          report.outcomes[item.id] = { status: "waiting", ...halt };
          continue;
        }
        await store.setLock({ owner, expiresAt: now() + LOCK_TTL_MS }); // keep the lease while working
        try {
          const result = await send(item);
          await remove(item.id);
          report.outcomes[item.id] = { status: "sent", result };
          report.sent.push(item);
        } catch (e) {
          const v = classify(e);
          if (v.action === "drop") {
            await remove(item.id);
            report.outcomes[item.id] = { status: "dropped", message: v.message };
            report.dropped.push({ item, message: v.message });
            continue;
          }
          const blocked = v.action === "retry" ? undefined : v.action;
          await mutate((items) => ({
            items: items.map((i) => {
              if (i.id !== item.id) return i;
              const attempts = i.attempts + 1;
              const next: QueueItem = { ...i, attempts, nextAttemptAt: now() + backoffMs(attempts), lastError: v.message, blocked };
              if (!blocked) delete next.blocked;
              return next;
            }),
            value: undefined,
          }));
          const reason = blocked ?? "offline";
          report.outcomes[item.id] = { status: "waiting", reason, message: v.message };
          if (v.stop) halt = { reason, message: v.message };
        }
      }
      return report;
    } finally {
      report.remaining = await list();
      await release();
    }
  }

  /** The soonest time any item is due again (for scheduling), or null when the queue is empty. */
  async function nextDue(): Promise<number | null> {
    const items = await store.getItems();
    return items.length ? Math.min(...items.map((i) => i.nextAttemptAt)) : null;
  }

  return { enqueue, remove, list, flush, nextDue, owner };
}

export type Queue = ReturnType<typeof createQueue>;

const order = (items: QueueItem[]) => [...items].sort((a, b) => a.createdAt - b.createdAt || (a.id < b.id ? -1 : 1));

/** What the toolbar badge should say about the queue: nothing, "!" (needs the user) or how many are waiting. */
export function badgeState(items: QueueItem[]): { text: string; color: string; title: string } {
  if (!items.length) return { text: "", color: "#6b6f76", title: "Save to Scrollback" };
  const n = items.length;
  const waiting = `${n} save${n === 1 ? "" : "s"} waiting to upload`;
  if (items.some((i) => i.blocked)) {
    const why = items.some((i) => i.blocked === "auth") ? "the access token needs fixing" : "connect Scrollback in settings";
    return { text: "!", color: "#d97706", title: `${waiting} — ${why}` };
  }
  return { text: String(n), color: "#6b6f76", title: `${waiting} — they'll go when Scrollback is reachable` };
}

/** In-memory store, for tests and Node scripts. */
export function memoryStore(initial: QueueItem[] = []): QueueStore & { items: QueueItem[]; lock: Lock | null } {
  const s = {
    items: [...initial], lock: null as Lock | null,
    getItems: async () => s.items.map((i) => ({ ...i })),
    setItems: async (items: QueueItem[]) => { s.items = items.map((i) => ({ ...i })); },
    getLock: async () => s.lock,
    setLock: async (l: Lock | null) => { s.lock = l; },
  };
  return s;
}

export async function blobToBase64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

export function base64ToBlob(data: string, type: string): Blob {
  const bin = atob(data);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type });
}
