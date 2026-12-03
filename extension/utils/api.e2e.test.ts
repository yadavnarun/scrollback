/**
 * Against a real (throwaway!) Scrollback: SCROLLBACK_E2E_SERVER=http://localhost:47699 SCROLLBACK_E2E_TOKEN=… npm test
 * Saves a link and an image, checks duplicates and auth, then deletes what it created. Skipped without the env vars.
 */
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { createClient } from "./api";

declare const process: { env: Record<string, string | undefined> }; // vitest runs in node
const server = process.env.SCROLLBACK_E2E_SERVER;
const token = process.env.SCROLLBACK_E2E_TOKEN;

describe.skipIf(!server || !token)("e2e against a demo Scrollback", () => {
  let c: ReturnType<typeof createClient>;
  beforeAll(() => { c = createClient({ server: server!, token: token! }); });
  const created: number[] = [];
  afterAll(async () => { for (const id of created) await c.deleteItem(id); });

  it("checks the access code", async () => {
    expect(await c.me()).toEqual({ ok: true });
    await expect(createClient({ server: server!, token: "wrong" }).me()).rejects.toMatchObject({ code: "unauthorized" });
  });

  it("saves a link, then reports it as a duplicate", async () => {
    const url = `https://example.com/scrollback-extension-e2e/${Date.now()}?utm_source=x`;
    const first = await c.saveLink(url, "e2e note");
    expect(first.kind).toBe("saved");
    if (first.kind !== "following") created.push(first.id);
    const again = await c.saveLink(url);
    expect(again).toMatchObject({ kind: "duplicate", openUrl: first.openUrl });
  });

  it("uploads an image", async () => {
    // a unique 1×1 PNG-ish payload: the server dedupes on content hash
    const png = Uint8Array.from(atob("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="), (ch) => ch.charCodeAt(0));
    const blob = new Blob([png, new TextEncoder().encode(String(Date.now()))], { type: "image/png" });
    const r = await c.uploadImage(blob, "e2e.png", "From https://example.com/page");
    expect(r.kind).toBe("saved");
    if (r.kind !== "following") created.push(r.id);
  });

  it("explains unreachable servers", async () => {
    await expect(createClient({ server: "http://127.0.0.1:9", token: "x" }).me()).rejects.toMatchObject({ code: "unreachable" });
  });
});
