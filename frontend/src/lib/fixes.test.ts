import { describe, expect, it } from "vitest";
import { mergeFirstPage } from "./ux";
import { serialized } from "./outbox";
import { takeAndUpload, type InboxCache } from "./share";

describe("mergeFirstPage", () => {
  it("updates items in place, adds new ones on top, keeps scrolled pages", () => {
    const old = [{ id: 3, v: "a" }, { id: 2, v: "a" }, { id: 1, v: "a" }];
    const fresh = [{ id: 4, v: "new" }, { id: 3, v: "b" }];
    expect(mergeFirstPage(old, fresh)).toEqual([{ id: 4, v: "new" }, { id: 3, v: "b" }, { id: 2, v: "a" }, { id: 1, v: "a" }]);
  });
});

describe("serialized", () => {
  it("never runs two calls at once", async () => {
    let running = 0, max = 0;
    const fn = serialized(async () => { running++; max = Math.max(max, running); await new Promise((r) => setTimeout(r, 5)); running--; });
    await Promise.all([fn(), fn(), fn()]);
    expect(max).toBe(1);
  });
});

describe("takeAndUpload skipping rejected files", () => {
  it("skips a file the server rejects and uploads the rest", async () => {
    const store = new Map<string, Response>();
    for (let i = 0; i < 3; i++) store.set(`/share-inbox/${i}`, new Response(new Blob(["x" + i]), { headers: { "x-filename": `f${i}.png`, "content-type": "image/png" } }));
    const cache: InboxCache = { match: async (k) => store.get(k)?.clone(), delete: async (k) => store.delete(k) };
    const res = await takeAndUpload(cache, 3, async (f) => {
      if (f.name === "f1.png") throw Object.assign(new Error("too large"), { status: 413 });
      return f.name;
    });
    expect(res).toEqual(["f0.png", "f2.png"]);
    expect(store.size).toBe(0);
  });
});
