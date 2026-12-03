import { describe, expect, it } from "vitest";
import { highlight, loadRecent, pushRecent, queryTerms, removeRecent, snippetWindow, topicFacets } from "./search";

describe("queryTerms", () => {
  it("drops stopwords, keeps the interpreted query's words, longest first", () => {
    expect(queryTerms("how to price", "pricing strategy")).toEqual(["strategy", "pricing", "price"]);
  });
  it("keeps Hindi words", () => {
    expect(queryTerms("पैसा kaise bachaye")).toEqual(["bachaye", "पैसा"]);
  });
});

describe("highlight", () => {
  it("matches at word starts, case-insensitively", () => {
    const segs = highlight("Pricing is a signal; spriced is not.", ["price", "pric"]);
    expect(segs.filter((s) => s.hit).map((s) => s.text)).toEqual(["Pricing"]);
    expect(segs.map((s) => s.text).join("")).toBe("Pricing is a signal; spriced is not.");
  });
  it("handles Devanagari with vowel signs", () => {
    const segs = highlight("असली पैसा बचत में है", ["पैसा"]);
    expect(segs.filter((s) => s.hit).map((s) => s.text)).toEqual(["पैसा"]);
  });
  it("no terms → plain", () => {
    expect(highlight("abc", [])).toEqual([{ text: "abc", hit: false }]);
  });
});

describe("snippetWindow", () => {
  it("sets the server's cut marks as a real ellipsis", () => {
    expect(snippetWindow("...highlights the hook...", ["hook"])).toBe("…highlights the hook…");
    const long = "... " + "word ".repeat(20) + "hook here";
    expect(snippetWindow(long, ["hook"])).toMatch(/^…[^.…]/);
  });
  it("leaves early matches alone and pulls late matches forward", () => {
    expect(snippetWindow("Loss aversion matters", ["loss"])).toBe("Loss aversion matters");
    const long = "word ".repeat(40) + "volcanic ash concrete";
    const w = snippetWindow(long, ["volcanic"]);
    expect(w.startsWith("…")).toBe(true);
    expect(w.indexOf("volcanic")).toBeLessThan(60);
  });
});

describe("topicFacets", () => {
  it("counts and sorts", () => {
    const f = topicFacets([{ topics: [{ id: 1, name: "B" }] }, { topics: [{ id: 2, name: "A" }, { id: 1, name: "B" }] }]);
    expect(f.map((t) => [t.name, t.n])).toEqual([["B", 2], ["A", 1]]);
  });
});

describe("recent searches", () => {
  const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; };
  it("dedupes case-insensitively, newest first, capped", () => {
    const s = mem();
    pushRecent("stoics", s); pushRecent("Pricing", s); pushRecent("pricing", s);
    expect(loadRecent(s)).toEqual(["pricing", "stoics"]);
    for (let i = 0; i < 20; i++) pushRecent(`q${i}`, s);
    expect(loadRecent(s)).toHaveLength(8);
    expect(removeRecent("q19", s)[0]).toBe("q18");
  });
  it("survives broken storage", () => {
    const bad = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } };
    expect(loadRecent(bad)).toEqual([]);
    expect(pushRecent("a", bad)).toEqual(["a"]);
    expect(loadRecent(null)).toEqual([]);
  });
});
