import { describe, expect, it, vi } from "vitest";
import { createClient, ScrollbackError, type SaveResult } from "./api";
import { backoffMs, badgeState, base64ToBlob, blobToBase64, classify, createQueue, memoryStore, MAX_STORED_IMAGE_BYTES,
  type QueueDraft, type QueueItem, type Sender } from "./queue";

const saved = (id: number): SaveResult =>
  ({ kind: "saved", id, status: "queued", openUrl: `https://r.example.com/reels/${id}`, vaultIds: [], addedTo: [] });
const link = (url: string, extra: Partial<QueueDraft> = {}): QueueDraft => ({ kind: "link", url, vaults: null, ...extra });

/** A queue on a memory store with a controllable clock and a scripted sender. */
function setup(send: Sender = async () => saved(1), initial: QueueItem[] = []) {
  const store = memoryStore(initial);
  let t = 1_000_000;
  const clock = { now: () => t, advance: (ms: number) => { t += ms; } };
  let n = 0;
  const sendFn = vi.fn(send);
  const queue = createQueue({ store, sender: () => sendFn, now: clock.now, owner: "bg", newId: () => `i${++n}` });
  return { store, clock, send: sendFn, queue };
}

const fail = (code: ScrollbackError["code"], status?: number, fromServer = false) =>
  new ScrollbackError(code, `${code} ${status ?? ""}`.trim(), status, fromServer);

describe("enqueue", () => {
  it("starts from an empty store (no migration) and keeps FIFO order", async () => {
    const { queue, clock } = setup();
    expect(await queue.list()).toEqual([]);
    await queue.enqueue(link("https://a.example"));
    clock.advance(10);
    await queue.enqueue(link("https://b.example"));
    expect((await queue.list()).map((i) => i.url)).toEqual(["https://a.example", "https://b.example"]);
    expect(await queue.nextDue()).toBe(1_000_000);
  });

  it("dedupes the same URL + vaults while waiting, keeping the newer note", async () => {
    const { queue } = setup();
    const a = await queue.enqueue(link("https://a.example", { note: "first", vaults: [1, 2] }));
    const b = await queue.enqueue(link("https://a.example", { note: "second", vaults: [1, 2] }));
    const c = await queue.enqueue(link("https://a.example", { note: "  ", vaults: [1, 2] }));
    expect(b).toMatchObject({ deduped: true, item: { id: a.item.id, note: "second" } });
    expect(c.item.note).toBe("second");
    // different vaults or kind = a different save
    await queue.enqueue(link("https://a.example", { vaults: [1] }));
    await queue.enqueue({ kind: "image", url: "https://a.example", vaults: [1, 2] });
    expect(await queue.list()).toHaveLength(3);
  });

  it("never stores the access token, and drops stored images beyond the storage budget", async () => {
    const { queue, store } = setup();
    const big = "A".repeat(Math.ceil((MAX_STORED_IMAGE_BYTES * 0.6) / 3) * 4); // ~60% of the budget, as base64
    await queue.enqueue({ kind: "image", url: "https://i.example/1.png", vaults: null, image: { data: big, type: "image/png", filename: "1.png" } });
    await queue.enqueue({ kind: "image", url: "https://i.example/2.png", vaults: null, image: { data: big, type: "image/png", filename: "2.png" } });
    expect(store.items[0]!.image).toBeDefined();
    expect(store.items[1]!.image).toBeUndefined(); // kept as its address; downloaded again at send time
    expect(JSON.stringify(store.items)).not.toMatch(/token|Bearer|sbp_/);
  });
});

describe("flush", () => {
  it("removes items that were sent and reports the result", async () => {
    const { queue, send } = setup(async (i) => saved(i.url.length));
    const { item } = await queue.enqueue(link("https://a.example"));
    const r = await queue.flush();
    expect(send).toHaveBeenCalledTimes(1);
    expect(r.outcomes[item.id]).toEqual({ status: "sent", result: saved(item.url.length) });
    expect(r.remaining).toEqual([]);
    expect(await queue.list()).toEqual([]);
  });

  it("keeps items when the server is unreachable, stops trying the rest, and backs off", async () => {
    const { queue, send, clock } = setup(async () => { throw fail("unreachable"); });
    const a = await queue.enqueue(link("https://a.example"));
    const b = await queue.enqueue(link("https://b.example"));
    const r = await queue.flush();
    expect(send).toHaveBeenCalledTimes(1); // the first failure says the server is down: don't hammer it
    expect(r.outcomes[a.item.id]).toMatchObject({ status: "waiting", reason: "offline" });
    expect(r.outcomes[b.item.id]).toMatchObject({ status: "waiting", reason: "offline" });
    const [ia, ib] = await queue.list();
    expect(ia).toMatchObject({ attempts: 1, nextAttemptAt: clock.now() + 60_000, lastError: "unreachable" });
    expect(ib).toMatchObject({ attempts: 0 });

    // A periodic (not forced) flush only tries what's due: b now, a after its backoff.
    send.mockClear();
    await queue.flush();
    expect(send.mock.calls.map(([i]) => i.url)).toEqual(["https://b.example"]);
    send.mockClear();
    clock.advance(60_000);
    await queue.flush();
    expect(send.mock.calls[0]![0].url).toBe("https://a.example");
  });

  it("a forced flush ignores backoff", async () => {
    const { queue, send } = setup(async () => { throw fail("unreachable"); });
    await queue.enqueue(link("https://a.example"));
    await queue.flush();
    await queue.flush();
    expect(send).toHaveBeenCalledTimes(1);
    await queue.flush({ force: true });
    expect(send).toHaveBeenCalledTimes(2);
    expect((await queue.list())[0]!.attempts).toBe(2);
  });

  it("drops items the server refuses for good and keeps going", async () => {
    const { queue, send } = setup(async (i) => {
      if (i.url.includes("bad")) throw fail("rejected", 422, true);
      return saved(2);
    });
    const bad = await queue.enqueue(link("https://bad.example"));
    const good = await queue.enqueue(link("https://good.example"));
    const r = await queue.flush();
    expect(send).toHaveBeenCalledTimes(2);
    expect(r.outcomes[bad.item.id]).toEqual({ status: "dropped", message: "rejected 422" });
    expect(r.dropped.map((d) => d.item.url)).toEqual(["https://bad.example"]);
    expect(r.outcomes[good.item.id]!.status).toBe("sent");
    expect(await queue.list()).toEqual([]);
  });

  it("keeps items blocked on a wrong token or missing setup, and sends them once fixed", async () => {
    let state: "auth" | "setup" | "ok" = "setup";
    const { queue } = setup(async () => {
      if (state === "setup") throw fail("not_configured");
      if (state === "auth") throw fail("unauthorized", 401);
      return saved(3);
    });
    const { item } = await queue.enqueue(link("https://a.example"));
    expect((await queue.flush()).outcomes[item.id]).toMatchObject({ status: "waiting", reason: "setup" });
    expect((await queue.list())[0]!.blocked).toBe("setup");
    state = "auth";
    expect((await queue.flush({ force: true })).outcomes[item.id]).toMatchObject({ status: "waiting", reason: "auth" });
    expect((await queue.list())[0]!.blocked).toBe("auth");
    state = "ok";
    expect((await queue.flush({ force: true })).outcomes[item.id]!.status).toBe("sent");
  });

  it("records a failure to even create a sender (not configured) on the items", async () => {
    const store = memoryStore();
    const queue = createQueue({ store, sender: () => { throw fail("not_configured"); }, owner: "bg" });
    const { item } = await queue.enqueue(link("https://a.example"));
    expect((await queue.flush()).outcomes[item.id]).toMatchObject({ status: "waiting", reason: "setup" });
  });

  it("runs one flush at a time in this context, in call order", async () => {
    let active = 0, maxActive = 0;
    const { queue, send } = setup(async () => {
      active++; maxActive = Math.max(maxActive, active);
      await new Promise((r) => setTimeout(r, 5));
      active--;
      return saved(1);
    });
    await queue.enqueue(link("https://a.example"));
    const p1 = queue.flush();
    const { item } = await queue.enqueue(link("https://b.example")); // enqueued during a flush: not lost
    const [r1, r2] = await Promise.all([p1, queue.flush({ force: true })]);
    expect(maxActive).toBe(1);
    expect(r1.sent.length + r2.sent.length).toBe(2);
    expect(r2.outcomes[item.id]?.status ?? r1.outcomes[item.id]?.status).toBe("sent");
    expect(send).toHaveBeenCalledTimes(2);
    expect(await queue.list()).toEqual([]);
  });

  it("respects another context's fresh storage lock, but not a stale one", async () => {
    const { queue, store, send, clock } = setup();
    await queue.enqueue(link("https://a.example"));
    store.lock = { owner: "other", expiresAt: clock.now() + 30_000 };
    const r = await queue.flush({ force: true });
    expect(r.ran).toBe(false);
    expect(send).not.toHaveBeenCalled();
    expect(r.remaining).toHaveLength(1);
    clock.advance(31_000); // the other worker died mid-flush; its lease expired
    expect((await queue.flush({ force: true })).ran).toBe(true);
    expect(send).toHaveBeenCalledTimes(1);
    expect(store.lock).toBeNull(); // released
  });
});

describe("classify", () => {
  const verdict = (e: unknown) => { const v = classify(e); return [v.action, v.stop]; };

  it("retries network failures, timeouts, gateway errors and rate limits", () => {
    expect(verdict(fail("unreachable"))).toEqual(["retry", true]);
    for (const s of [429, 502, 503, 504, 530]) expect(verdict(fail("server", s))).toEqual(["retry", true]);
    expect(verdict(fail("server", 500))).toEqual(["retry", true]); // bare error page
    expect(verdict(fail("server", 500, true))).toEqual(["retry", false]); // Scrollback's own: maybe just this item
    expect(verdict(new TypeError("boom"))).toEqual(["retry", false]);
  });

  it("waits for the user on auth and setup problems", () => {
    expect(verdict(fail("unauthorized", 401))).toEqual(["auth", true]);
    expect(verdict(fail("rejected", 403))).toEqual(["auth", true]); // a proxy / Access wall
    expect(verdict(fail("not_configured"))).toEqual(["setup", true]);
    expect(verdict(fail("no_permission"))).toEqual(["setup", true]);
  });

  it("drops what the server will never accept", () => {
    for (const s of [400, 413, 415, 422]) expect(verdict(fail("rejected", s, true))).toEqual(["drop", false]);
    expect(verdict(fail("rejected", 403, true))).toEqual(["drop", false]); // a vault you can only view
  });

  it("classifies real client errors", async () => {
    const settings = { server: "https://r.example.com", token: "t" };
    const html = (status: number) => new Response("<html>tunnel down</html>", { status, headers: { "Content-Type": "text/html" } });
    const json = (status: number, detail: string) => new Response(JSON.stringify({ detail }), { status });
    const via = async (r: Response | Error) => {
      const c = createClient(settings, (async () => { if (r instanceof Error) throw r; return r; }) as typeof fetch);
      return classify(await c.saveLink("https://a.example").catch((e) => e)).action;
    };
    expect(await via(new TypeError("Failed to fetch"))).toBe("retry");
    expect(await via(html(530))).toBe("retry");
    expect(await via(html(502))).toBe("retry");
    expect(await via(json(429, "slow down"))).toBe("retry");
    expect(await via(json(401, "no"))).toBe("auth");
    expect(await via(html(403))).toBe("auth");
    expect(await via(json(403, "You can't add to the vault 'X' (viewer)"))).toBe("drop");
    expect(await via(json(415, "Not an image or document"))).toBe("drop");
    expect(await via(json(422, "No URL found"))).toBe("drop");
  });

  it("treats a timeout as unreachable", async () => {
    const hang = ((_: string, init: RequestInit) => new Promise((_r, reject) => {
      init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    })) as unknown as typeof fetch;
    const c = createClient({ server: "https://r.example.com", token: "t" }, hang, { timeoutMs: 20 });
    const e = await c.saveLink("https://a.example").catch((x) => x);
    expect(e).toMatchObject({ code: "unreachable" });
    expect(e.message).toMatch(/didn't answer in time/);
    expect(classify(e).action).toBe("retry");
  });
});

describe("backoff and badge", () => {
  it("doubles from 1 minute, capped at 30", () => {
    expect([1, 2, 3, 4, 5, 6, 7, 20].map((n) => backoffMs(n) / 60_000)).toEqual([1, 2, 4, 8, 16, 30, 30, 30]);
  });

  it("shows the number waiting, or ! when the user has to fix something", () => {
    const item = (extra: Partial<QueueItem> = {}): QueueItem =>
      ({ id: "x", kind: "link", url: "https://a.example", vaults: null, createdAt: 0, attempts: 1, nextAttemptAt: 0, ...extra });
    expect(badgeState([]).text).toBe("");
    expect(badgeState([item(), item()])).toMatchObject({ text: "2", color: "#6b6f76" });
    expect(badgeState([item(), item({ blocked: "auth" })])).toMatchObject({ text: "!", title: expect.stringMatching(/access token/) });
  });
});

describe("base64 images", () => {
  it("round-trips", async () => {
    const bytes = Uint8Array.from({ length: 70_000 }, (_, i) => i % 256);
    const b64 = await blobToBase64(new Blob([bytes], { type: "image/png" }));
    const back = base64ToBlob(b64, "image/png");
    expect(back.type).toBe("image/png");
    expect(new Uint8Array(await back.arrayBuffer())).toEqual(bytes);
  });
});
