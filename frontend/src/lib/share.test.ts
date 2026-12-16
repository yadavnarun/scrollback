import { describe, expect, it } from "vitest";
import { isInstagramLink, kindLabel, shareRedirect, sourceLabel } from "./share";

describe("shareRedirect", () => {
  it("sends shared files to the upload flow", () => {
    expect(shareRedirect({ text: "my note" }, 2)).toBe("/share?files=2&text=my+note");
  });
  it("passes links through", () => {
    expect(shareRedirect({ url: "https://youtu.be/x", title: "T" }, 0)).toBe("/share?title=T&url=https%3A%2F%2Fyoutu.be%2Fx");
  });
  it("says what the shared files are", () => {
    expect(shareRedirect({}, 1, "document")).toBe("/share?files=1&fk=document");
    expect(shareRedirect({ url: "https://x" }, 0, "document")).toBe("/share?url=https%3A%2F%2Fx");
  });
  it("drops empty fields", () => {
    expect(shareRedirect({ text: "", title: undefined }, 0)).toBe("/share");
  });
});

describe("kindLabel", () => {
  it("labels kinds", () => {
    expect(kindLabel("youtube")).toBe("YouTube");
    expect(kindLabel("hn")).toBe("Hacker News");
    expect(kindLabel("bluesky")).toBe("Bluesky");
    expect(kindLabel("tiktok")).toBe("TikTok");
    expect(kindLabel("image")).toBe("Screenshot");
    expect(kindLabel("video")).toBe("Screen recording");
    expect(kindLabel("note")).toBe("Saved answer");
    expect(kindLabel("weird")).toBe("weird");
    expect(kindLabel("document")).toBe("Document");
    expect(kindLabel("audio")).toBe("Audio");
  });
  it("names sources as groups", () => {
    expect(sourceLabel("document")).toBe("Documents");
    expect(sourceLabel("audio")).toBe("Audio");
    expect(sourceLabel("youtube")).toBe("YouTube");
  });
});

import { takeAndUpload, type InboxCache } from "./share";

function fakeCache(n: number) {
  const store = new Map<string, Response>();
  for (let i = 0; i < n; i++) store.set(`/share-inbox/${i}`, new Response(new Blob(["img" + i], { type: "image/png" }), { headers: { "content-type": "image/png", "x-filename": `f${i}.png` } }));
  const cache: InboxCache = {
    match: async (k) => store.get(k)?.clone(),
    delete: async (k) => store.delete(k),
  };
  return { cache, store };
}

describe("takeAndUpload", () => {
  it("removes files from the inbox only after they upload", async () => {
    const { cache, store } = fakeCache(2);
    const names: string[] = [];
    const res = await takeAndUpload(cache, 2, async (f) => { names.push(f.name); return { id: names.length, duplicate: false }; });
    expect(names).toEqual(["f0.png", "f1.png"]);
    expect(res.map((r) => r.id)).toEqual([1, 2]);
    expect(store.size).toBe(0);
  });
  it("keeps files when an upload fails so the user can retry", async () => {
    const { cache, store } = fakeCache(2);
    await expect(takeAndUpload(cache, 2, async () => { throw new Error("Failed to fetch"); })).rejects.toThrow("Failed to fetch");
    expect(store.size).toBe(2);
  });
});

describe("takeAndUpload with documents", () => {
  it("sends a typeless document as bytes, not as a JPEG", async () => {
    const store = new Map<string, Response>([["/share-inbox/0", new Response("%PDF", { headers: { "x-filename": "paper.pdf" } })]]);
    store.get("/share-inbox/0")!.headers.delete("content-type");
    const cache = { match: async (k: string) => store.get(k), delete: async (k: string) => store.delete(k) };
    const types: string[] = [];
    await takeAndUpload(cache, 1, async (f) => { types.push(f.type); return 1; });
    expect(types).toEqual(["application/octet-stream"]);
  });
});

describe("takeAndUpload reports rejected files", () => {
  it("calls onReject for a 415 and keeps going", async () => {
    const store = new Map<string, Response>([["/share-inbox/0", new Response("junk")], ["/share-inbox/1", new Response("ok")]]);
    const cache = { match: async (k: string) => store.get(k), delete: async (k: string) => store.delete(k) };
    const rejected: unknown[] = [];
    let n = 0;
    const out = await takeAndUpload(cache, 2, async () => { if (n++ === 0) throw Object.assign(new Error("That file isn't an image or a video"), { status: 415 }); return "id"; },
      (_f, e) => rejected.push(e));
    expect(out).toEqual(["id"]);
    expect(rejected).toHaveLength(1);
    expect(store.size).toBe(0);
  });
});

describe("isInstagramLink", () => {
  it("spots Instagram links, bare or in shared text", () => {
    expect(isInstagramLink("https://www.instagram.com/reel/abc/")).toBe(true);
    expect(isInstagramLink("instagram.com/p/xyz")).toBe(true);
    expect(isInstagramLink("Look at this https://instagr.am/p/1")).toBe(true);
    expect(isInstagramLink("https://youtube.com/watch?v=1")).toBe(false);
    expect(isInstagramLink("https://notinstagram.company.com/x")).toBe(false);
    expect(isInstagramLink("")).toBe(false);
  });
});
