import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeBrowser } from "wxt/testing/fake-browser";
import { createQueue } from "./queue";
import { browserSender, browserStore, imageDraft, queueItem } from "./queue-browser";
import { lastVaultsItem, settingsItem } from "./settings";

const SERVER = "https://r.example.com";
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const me = {
  ok: true, user: { id: 2, name: "Ana" }, personal_vault_id: 10,
  vaults: [{ id: 10, name: "Ana", kind: "personal", role: "owner" }, { id: 20, name: "Crew", kind: "shared", role: "editor" }],
};

describe("browser queue", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(async () => {
    fakeBrowser.reset();
    vi.spyOn(fakeBrowser.permissions, "contains").mockImplementation(async () => true as never);
    fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/me")) return json(200, me);
      if (url.endsWith("/api/reels")) return json(201, { id: 7, status: "queued", duplicate: false, vault_ids: JSON.parse(init!.body as string).vaults ?? [10] });
      if (url.endsWith("/api/reels/upload")) return json(201, { id: 8, status: "queued", duplicate: false });
      if (url.startsWith("https://img.example/")) return new Response(new Blob([new Uint8Array([137, 80, 78, 71])], { type: "image/png" }));
      throw new TypeError("Failed to fetch");
    });
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  const queue = () => createQueue({ store: browserStore, sender: browserSender, owner: "bg" });

  it("queues in storage.local while not configured, then sends once connected — token never stored in the queue", async () => {
    const q = queue();
    const { item } = await q.enqueue({ kind: "link", url: "https://a.example", vaults: "last-used", note: "n" });
    expect((await q.flush()).outcomes[item.id]).toMatchObject({ status: "waiting", reason: "setup" });
    expect((await fakeBrowser.storage.local.get("queue")).queue).toHaveLength(1);

    await settingsItem.setValue({ server: SERVER, token: "sbp_secret" });
    await lastVaultsItem.setValue({ server: SERVER, userId: 2, ids: [20] });
    const r = await q.flush({ force: true });
    expect(r.outcomes[item.id]).toMatchObject({ status: "sent", result: { id: 7 } });
    // "last-used" resolved at send time: the remembered shared vault
    const save = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/reels"))!;
    expect(JSON.parse(save[1].body)).toEqual({ text: "https://a.example", note: "n", vaults: [20] });
    expect(await queueItem.getValue()).toEqual([]);
    expect(JSON.stringify(await fakeBrowser.storage.local.get("queue"))).not.toContain("sbp_secret");
  });

  it("keeps a save when the server is down (the vault lookup fails too) instead of sending it to the wrong vault", async () => {
    await settingsItem.setValue({ server: SERVER, token: "sbp_secret" });
    fetchMock.mockImplementation(async () => { throw new TypeError("Failed to fetch"); });
    const q = queue();
    const { item } = await q.enqueue({ kind: "link", url: "https://a.example", vaults: "last-used" });
    expect((await q.flush()).outcomes[item.id]).toMatchObject({ status: "waiting", reason: "offline" });
    expect(await queueItem.getValue()).toHaveLength(1);
  });

  it("keeps small images as base64 and uploads them later", async () => {
    await settingsItem.setValue({ server: SERVER, token: "sbp_secret" });
    const draft = await imageDraft("https://img.example/cat.png", "Cats — https://example.com", null, "Image · Cats");
    expect(draft.image).toMatchObject({ type: "image/png", filename: "cat.png" });
    const q = queue();
    const { item } = await q.enqueue(draft);
    fetchMock.mockClear();
    expect((await q.flush()).outcomes[item.id]).toMatchObject({ status: "sent", result: { id: 8 } });
    expect(fetchMock.mock.calls.map(([u]) => u)).toEqual([`${SERVER}/api/reels/upload`]); // not downloaded again
  });

  it("falls back to saving the image's address when it can't be downloaded", async () => {
    await settingsItem.setValue({ server: SERVER, token: "sbp_secret" });
    const draft = await imageDraft("https://cdn.example/private.png", "Page — https://example.com", null);
    expect(draft.image).toBeUndefined();
    const q = queue();
    const { item } = await q.enqueue(draft);
    expect((await q.flush()).outcomes[item.id]!.status).toBe("sent");
    const save = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/reels"))!;
    expect(JSON.parse(save[1].body)).toEqual({ text: "https://cdn.example/private.png", note: "Image from Page — https://example.com" });
  });
});
