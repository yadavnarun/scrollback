/// <reference lib="webworker" />
import { Queue } from "workbox-background-sync";
import { cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from "workbox-precaching";
import { NavigationRoute, registerRoute } from "workbox-routing";
import { commonKind } from "./lib/files";
import { SHARE_CACHE, shareRedirect } from "./lib/share";
import { dropMessage, legacyIdbOutbox, migrateLegacy, shareQueue, StillOffline, type OutboxEvent, type OutboxRequest } from "./lib/outbox";

declare const self: ServiceWorkerGlobalScope;

precacheAndRoute(self.__WB_MANIFEST);
cleanupOutdatedCaches();
registerRoute(new NavigationRoute(createHandlerBoundToURL("/index.html"), { denylist: [/^\/api\//, /^\/media\//, /^\/share-target/, /\.shortcut$/] }));

// --- Updates -------------------------------------------------------------------------------------
// A new version waits until the page says it's a good moment (src/lib/freshness.ts → SKIP_WAITING),
// so nobody is reloaded mid-note. Versions before this one have no message handler and their pages
// don't know to ask, so when replacing one of those, take over straight away as they used to.
function answers(sw: ServiceWorker, ms = 1000): Promise<boolean> {
  return new Promise((resolve) => {
    const ch = new MessageChannel();
    const t = setTimeout(() => resolve(false), ms);
    ch.port1.onmessage = () => { clearTimeout(t); resolve(true); };
    sw.postMessage({ type: "PING" }, [ch.port2]);
  });
}
self.addEventListener("install", (e) => e.waitUntil((async () => {
  const active = self.registration.active;
  if (!active || !(await answers(active))) await self.skipWaiting();
})()));
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

// --- Shares waiting on the phone -----------------------------------------------------------------
// A Workbox background-sync queue: requests live in IndexedDB and are replayed on the `sync` event
// (Android Chrome — even with the app closed). Where Background Sync doesn't exist, Workbox replays
// whenever the worker starts, and the page asks for a replay on app start / `online` / every minute.
async function tell(msg: OutboxEvent) {
  const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const w of wins) w.postMessage(msg);
  return wins.length;
}

async function dropped(label: string, why: string) {
  const message = dropMessage(label, why);
  if (await tell({ type: "outbox:dropped", message })) return;
  // App closed: let them know some other way.
  try { await self.registration.showNotification("Scrollback", { body: message, icon: "/icon-192.png", badge: "/icon-192.png", tag: "outbox-drop" }); } catch { /* no permission */ }
}

let shares: ReturnType<typeof shareQueue>;
let markReady!: (migration: Promise<unknown>) => void;
const ready = new Promise<unknown>((r) => { markReady = r; }); // queue built and old shares moved across

async function replay(): Promise<number> {
  await ready;
  const { sent, stalled } = await shares.replay();
  if (sent) await tell({ type: "outbox:changed" });
  if (stalled === "offline") throw new StillOffline(); // a failed sync event makes the browser retry later
  return sent;
}

const hasSync = "sync" in self.registration;
const queue = new Queue("shares", {
  maxRetentionTime: 60 * 24 * 365, // minutes — a share is never thrown away just for waiting
  // Without Background Sync, Workbox calls this once each time the worker starts.
  onSync: hasSync ? async () => { await replay(); } : () => replay().then(() => {}, () => {}),
});
shares = shareQueue(queue, (r) => fetch(r), dropped);
// Shares saved by versions before the Workbox queue: move them across once (the old DB is left empty).
markReady(migrateLegacy(legacyIdbOutbox, (p) => shares.add(p)).catch(() => 0));

self.addEventListener("sync", (event: any) => {
  if (event.tag === "outbox") event.waitUntil(replay()); // registered by versions before the Workbox queue
});

self.addEventListener("message", (event: ExtendableMessageEvent) => {
  const msg = event.data as OutboxRequest | { type: "SKIP_WAITING" } | { type: "PING" } | undefined;
  const port = event.ports[0];
  if (msg?.type === "SKIP_WAITING") { self.skipWaiting(); return; }
  if (msg?.type === "PING") { port?.postMessage({ result: "pong" }); return; }
  if (!msg?.type?.startsWith("outbox:")) return;
  event.waitUntil((async () => {
    try {
      await ready;
      let result: unknown;
      if (msg.type === "outbox:add") { result = await shares.add((msg as any).item); await tell({ type: "outbox:changed" }); }
      else if (msg.type === "outbox:count") result = await shares.count();
      else result = await replay().catch((e) => (e instanceof StillOffline ? 0 : Promise.reject(e)));
      port?.postMessage({ result });
    } catch (e: any) {
      port?.postMessage({ error: e?.message || "Couldn't keep the share on this phone" });
    }
  })());
});

// --- Android share sheet -------------------------------------------------------------------------
// POST /share-target (multipart): images, videos, documents and audio (accept list: lib/files.ts). Stash files, then hand off to the /share page, which uploads them
// with the signed-in session (and queues them above if the Mac can't be reached).
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "POST" || url.pathname !== "/share-target") return;
  event.respondWith((async () => {
    const form = await event.request.formData();
    const files = form.getAll("files").filter((f): f is File => f instanceof File && f.size > 0);
    const cache = await caches.open(SHARE_CACHE);
    for (const k of await cache.keys()) await cache.delete(k);
    await Promise.all(files.map((f, i) =>
      cache.put(`/share-inbox/${i}`, new Response(f, { headers: { "content-type": f.type, "x-filename": encodeURIComponent(f.name) } }))));
    const field = (k: string) => (form.get(k) as string | null) ?? undefined;
    return Response.redirect(shareRedirect({ title: field("title"), text: field("text"), url: field("url") }, files.length, commonKind(files) ?? "mixed"), 303);
  })());
});

// --- Notifications from the Mac (item filed / failed, daily recall reminder) ---------------------
self.addEventListener("push", (event: any) => {
  let data: { title?: string; body?: string; url?: string } = {};
  try { data = event.data?.json() ?? {}; } catch { data = { body: event.data?.text() }; }
  event.waitUntil(self.registration.showNotification(data.title || "Scrollback", {
    body: data.body || "", icon: "/icon-192.png", badge: "/icon-192.png", data: { url: data.url || "/" }, tag: data.url,
  }));
});

self.addEventListener("notificationclick", (event: any) => {
  event.notification.close();
  const url = event.notification.data?.url || "/";
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const w = wins[0] as WindowClient | undefined;
    if (w) {
      try { await w.navigate(url); return await w.focus(); } catch { /* window not controlled by this worker */ }
    }
    return self.clients.openWindow(url);
  })());
});
