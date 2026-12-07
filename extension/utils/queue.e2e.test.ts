/**
 * The offline queue against a real (throwaway!) Scrollback, with the real browser-side sender and storage.local (WXT's
 * fake browser). A local TCP proxy stands in for the tunnel: closed = Scrollback unreachable, open = reachable.
 *   SCROLLBACK_E2E_SERVER=http://localhost:47699 SCROLLBACK_E2E_TOKEN=… npm run test:e2e
 * Saves two links while "down" (they wait), brings it "up", flushes (both upload), then deletes what it created.
 */
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { fakeBrowser } from "wxt/testing/fake-browser";
import { createClient } from "./api";
import { createQueue } from "./queue";
import { browserSender, browserStore, queueItem } from "./queue-browser";
import { settingsItem } from "./settings";

declare const process: { env: Record<string, string | undefined> }; // vitest runs in node

// The bits of node:net used here (the extension doesn't depend on @types/node).
type Socket = { on(ev: string, cb: () => void): void; destroy(): void; pipe(s: Socket): Socket };
type Server = { listen(port: number, host: string, cb: () => void): void; close(cb: () => void): void; address(): unknown };
type Net = { createServer(cb: (s: Socket) => void): Server; connect(port: number, host: string): Socket };
const NODE_NET = "node:net";
const { createServer, connect } = (await import(/* @vite-ignore */ NODE_NET)) as Net;
const server = process.env.SCROLLBACK_E2E_SERVER;
const token = process.env.SCROLLBACK_E2E_TOKEN;

/** A TCP forwarder we can switch off and on, like a tunnel going down. */
function tunnel(target: URL) {
  let srv: Server | null = null;
  const sockets = new Set<Socket>();
  let port = 0;
  return {
    get url() { return `http://127.0.0.1:${port}`; },
    up: () => new Promise<void>((resolve) => {
      srv = createServer((client) => {
        const upstream = connect(Number(target.port || 80), target.hostname);
        for (const s of [client, upstream]) { sockets.add(s); s.on("close", () => sockets.delete(s)); s.on("error", () => s.destroy()); }
        client.pipe(upstream).pipe(client);
      });
      srv.listen(port, "127.0.0.1", () => { port = (srv!.address() as { port: number }).port; resolve(); });
    }),
    down: () => new Promise<void>((resolve) => {
      for (const s of sockets) s.destroy();
      if (!srv) return resolve();
      srv.close(() => resolve());
      srv = null;
    }),
  };
}

describe.skipIf(!server || !token)("offline queue e2e against a demo Scrollback", () => {
  const t = tunnel(new URL(server ?? "http://localhost"));
  const created: number[] = [];
  const direct = () => createClient({ server: server!, token: token! });

  beforeAll(async () => {
    fakeBrowser.reset();
    vi.spyOn(fakeBrowser.permissions, "contains").mockImplementation(async () => true as never);
    await t.up(); // learn a port, then take it down
    await t.down();
    await settingsItem.setValue({ server: t.url, token: token! });
  });
  afterAll(async () => {
    await t.down();
    for (const id of created) await direct().deleteItem(id).catch(() => {});
  });

  it("queues saves while Scrollback is unreachable and uploads them when it's back", async () => {
    const queue = createQueue({ store: browserStore, sender: browserSender, owner: "e2e" });
    const stamp = Date.now();
    const urls = [`https://example.com/scrollback-queue-e2e/${stamp}/a`, `https://example.com/scrollback-queue-e2e/${stamp}/b`];

    const a = await queue.enqueue({ kind: "link", url: urls[0]!, note: "queued while offline", vaults: "last-used" });
    const ra = await queue.flush({ force: true });
    expect(ra.outcomes[a.item.id]).toMatchObject({ status: "waiting", reason: "offline" });
    const b = await queue.enqueue({ kind: "link", url: urls[1]!, vaults: null });
    await queue.enqueue({ kind: "link", url: urls[1]!, vaults: null }); // saved twice: still one item
    const rb = await queue.flush({ force: true });
    expect(rb.outcomes[b.item.id]).toMatchObject({ status: "waiting", reason: "offline" });
    expect((await queueItem.getValue()).map((i) => i.url)).toEqual(urls);
    expect((await queueItem.getValue())[0]!.attempts).toBe(2);

    await t.up();
    const r = await queue.flush({ force: true });
    expect(r.sent.map((i) => i.url)).toEqual(urls);
    for (const i of r.sent) {
      const o = r.outcomes[i.id]!;
      if (o.status === "sent" && o.result.kind !== "following") created.push(o.result.id);
    }
    expect(created).toHaveLength(2);
    expect(await queueItem.getValue()).toEqual([]);
  });

  it("drops a save the server refuses for good", async () => {
    const queue = createQueue({ store: browserStore, sender: browserSender, owner: "e2e" });
    const { item } = await queue.enqueue({ kind: "link", url: "not a link at all", vaults: null });
    const r = await queue.flush({ force: true });
    expect(r.outcomes[item.id]).toMatchObject({ status: "dropped" });
    expect(await queueItem.getValue()).toEqual([]);
  });

  it("holds saves while the token is wrong", async () => {
    await settingsItem.setValue({ server: t.url, token: "wrong-token" });
    const queue = createQueue({ store: browserStore, sender: browserSender, owner: "e2e" });
    const { item } = await queue.enqueue({ kind: "link", url: `https://example.com/scrollback-queue-e2e/${Date.now()}/c`, vaults: null });
    expect((await queue.flush({ force: true })).outcomes[item.id]).toMatchObject({ status: "waiting", reason: "auth" });
    await queue.remove(item.id);
    await settingsItem.setValue({ server: t.url, token: token! });
  });
});
