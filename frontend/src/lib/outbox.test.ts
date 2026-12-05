import { describe, expect, it, vi } from "vitest";
import {
  askWorker, drainQueue, isUnreachable, migrateLegacy, pendingToRequest, shareKey, shareQueue,
  type LegacyOutbox, type Pending, type QueueEntry, type QueueLike,
} from "./outbox";

/** In-memory stand-in for workbox-background-sync's Queue (same push/shift/unshift/getAll semantics). */
function fakeQueue(): QueueLike & { entries: QueueEntry[] } {
  const entries: QueueEntry[] = [];
  return {
    entries,
    pushRequest: async (e) => { entries.push({ ...e, request: e.request.clone() }); },
    unshiftRequest: async (e) => { entries.unshift({ ...e, request: e.request.clone() }); },
    shiftRequest: async () => entries.shift(),
    getAll: async () => entries.map((e) => ({ ...e, request: e.request.clone() })),
    size: async () => entries.length,
  };
}

const json = (status: number, body: unknown = {}) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const bodyText = async (r: Request) => (await r.clone().json()).text as string;

describe("isUnreachable", () => {
  it("treats tunnel/server errors as unreachable", () => {
    expect(isUnreachable(530)).toBe(true);
    expect(isUnreachable(502)).toBe(true);
    expect(isUnreachable(0)).toBe(true);
    expect(isUnreachable(422)).toBe(false);
    expect(isUnreachable(401)).toBe(false);
  });
});

describe("pendingToRequest", () => {
  it("builds the same link POST the app makes", async () => {
    const r = pendingToRequest({ text: "https://a", note: "n" });
    expect(new URL(r.url).pathname).toBe("/api/reels");
    expect(r.method).toBe("POST");
    expect(r.headers.get("content-type")).toBe("application/json");
    expect(await r.json()).toEqual({ text: "https://a", note: "n" });
  });
  it("builds a multipart upload for files", async () => {
    const r = pendingToRequest({ file: new Blob(["img"], { type: "image/png" }), filename: "s.png", note: "look" });
    expect(new URL(r.url).pathname).toBe("/api/reels/upload");
    const fd = await r.formData();
    expect((fd.get("file") as File).name).toBe("s.png");
    expect(fd.get("note")).toBe("look");
  });
  it("keeps a document's type (and sends a typeless one as bytes)", async () => {
    const pdf = await pendingToRequest({ file: new Blob(["%PDF"], { type: "application/pdf" }), filename: "p.pdf" }).formData();
    expect((pdf.get("file") as File).type).toBe("application/pdf");
    const md = await pendingToRequest({ file: new Blob(["# hi"]), filename: "notes.md" }).formData();
    expect((md.get("file") as File).type).toBe("application/octet-stream");
  });
});

describe("shareQueue", () => {
  it("doesn't queue the same link or file twice", async () => {
    const q = fakeQueue();
    const s = shareQueue(q, async () => json(200));
    expect(await s.add({ text: "https://a" })).toBe(true);
    expect(await s.add({ text: " https://a " })).toBe(false);
    const img = new Blob(["img"], { type: "image/png" });
    expect(await s.add({ file: img, filename: "x.png" })).toBe(true);
    expect(await s.add({ file: img, filename: "x.png" })).toBe(false);
    expect(await s.count()).toBe(2);
    expect(shareKey({ text: "https://a" })).not.toBe(shareKey({ text: "https://b" }));
  });

  it("replays in order and removes only delivered shares", async () => {
    const q = fakeQueue();
    const sent: string[] = [];
    const s = shareQueue(q, async (r) => {
      const t = await bodyText(r);
      if (t === "https://b") throw new TypeError("Failed to fetch");
      sent.push(t);
      return json(200, { id: 1, duplicate: false });
    });
    for (const t of ["https://a", "https://b", "https://c"]) await s.add({ text: t });
    expect(await s.replay()).toEqual({ sent: 1, stalled: "offline" });
    expect(sent).toEqual(["https://a"]);
    expect(await Promise.all(q.entries.map((e) => bodyText(e.request)))).toEqual(["https://b", "https://c"]);
  });

  it("keeps shares when the tunnel answers 5xx, and when signed out", async () => {
    for (const [status, stalled] of [[530, "offline"], [502, "offline"], [401, "signed-out"]] as const) {
      const q = fakeQueue();
      const s = shareQueue(q, async () => json(status));
      await s.add({ text: "https://a" });
      expect(await s.replay()).toEqual({ sent: 0, stalled });
      expect(q.entries).toHaveLength(1);
    }
  });

  it("drops shares the server rejects for good and reports why", async () => {
    const q = fakeQueue();
    const dropped: string[] = [];
    const s = shareQueue(q, async (r) => (await bodyText(r)) === "not a link" ? json(422, { detail: "Share a link or an image" }) : json(200),
      (label, why) => dropped.push(`${label}: ${why}`));
    await s.add({ text: "not a link" });
    await s.add({ text: "https://ok" });
    expect(await s.replay()).toEqual({ sent: 1, stalled: null });
    expect(dropped).toEqual(["not a link: Share a link or an image"]);
    expect(q.entries).toEqual([]);
  });

  it("never runs two replays at once (sync event + app start)", async () => {
    const q = fakeQueue();
    let calls = 0;
    const s = shareQueue(q, async () => { calls++; await new Promise((r) => setTimeout(r, 5)); return json(200); });
    await s.add({ text: "https://a" });
    const [a, b] = await Promise.all([s.replay(), s.replay()]);
    expect(calls).toBe(1);
    expect(a.sent + b.sent).toBe(1);
  });

  it("keeps the original time of a share put back after a failed try", async () => {
    const q = fakeQueue();
    await drainQueue(q, async () => json(200)); // empty queue is fine
    await q.pushRequest({ request: pendingToRequest({ text: "https://a" }), timestamp: 123, metadata: { key: "k", label: "a" } });
    await drainQueue(q, async () => json(503));
    expect(q.entries[0].timestamp).toBe(123);
  });
});

describe("migrateLegacy", () => {
  function legacy(items: Pending[]): LegacyOutbox & { items: Pending[] } {
    const box = { items: [...items], all: async () => [...box.items], clear: async () => { box.items = []; } };
    return box;
  }
  it("moves old outbox shares into the queue once and empties the old store", async () => {
    const q = fakeQueue();
    const s = shareQueue(q);
    const old = legacy([{ id: 1, text: "https://a", created_at: 1 }, { id: 2, file: new Blob(["x"]), filename: "x.jpg" }]);
    expect(await migrateLegacy(old, s.add)).toBe(2);
    expect(old.items).toEqual([]);
    expect(await s.count()).toBe(2);
    expect(await migrateLegacy(old, s.add)).toBe(0);
    expect(await s.count()).toBe(2);
  });
  it("re-running after an interrupted migration doesn't duplicate", async () => {
    const q = fakeQueue();
    const s = shareQueue(q);
    await s.add({ text: "https://a" }); // got across before the interruption
    expect(await migrateLegacy(legacy([{ id: 1, text: "https://a" }, { id: 2, text: "https://b" }]), s.add)).toBe(2);
    expect(await s.count()).toBe(2);
  });
  it("leaves the old store alone if moving fails", async () => {
    const old = legacy([{ id: 1, text: "https://a" }]);
    await expect(migrateLegacy(old, async () => { throw new Error("quota"); })).rejects.toThrow("quota");
    expect(old.items).toHaveLength(1);
  });
});

describe("askWorker", () => {
  it("round-trips a request over a MessageChannel", async () => {
    const worker = { postMessage: vi.fn((msg: any, ports: MessagePort[]) => ports[0].postMessage({ result: msg.type === "outbox:count" ? 3 : null })) };
    expect(await askWorker<number>({ type: "outbox:count" }, 1000, worker as any)).toBe(3);
  });
  it("surfaces worker errors and missing workers", async () => {
    const worker = { postMessage: (_: any, ports: MessagePort[]) => ports[0].postMessage({ error: "disk full" }) };
    await expect(askWorker({ type: "outbox:add", item: { text: "x" } }, 1000, worker as any)).rejects.toThrow("disk full");
    await expect(askWorker({ type: "outbox:count" }, 1000, null)).rejects.toThrow(/can't keep shares offline/);
  });
  it("times out if the worker never answers", async () => {
    await expect(askWorker({ type: "outbox:count" }, 20, { postMessage: () => {} } as any)).rejects.toThrow(/didn't answer/);
  });
});

describe("shares into vaults", () => {
  it("carries the picked vaults in the queued request (JSON and upload)", async () => {
    const r = pendingToRequest({ text: "https://example.com/a", vaults: [1, 4] }, "http://h");
    expect(await r.json()).toEqual({ text: "https://example.com/a", vaults: [1, 4] });
    const plain = pendingToRequest({ text: "https://example.com/a" }, "http://h");
    expect(await plain.json()).toEqual({ text: "https://example.com/a" });
    const up = pendingToRequest({ file: new Blob(["x"], { type: "image/png" }), filename: "a.png", vaults: [4, 7] }, "http://h");
    expect((await up.formData()).getAll("vaults")).toEqual(["4", "7"]);
  });
});
