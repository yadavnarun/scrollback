import { describe, expect, it } from "vitest";
import { entitiesOf, failedBody, fmtDuration, hostOf, langOf, placeholderTitle, rawError, matchesFilter, pointFilters, pointOverline, savedCount, seedCard, sourceTabs, topTopics, updatePoint } from "./item";
import type { InsightT } from "./api";

const P = (importance: InsightT["importance"], kind: InsightT["kind"], id = 1): InsightT =>
  ({ id, text: "t", importance, kind, in_recall: false, try_it: null, practicing: false, at_s: null });

describe("key point filters", () => {
  it("only offers chips that narrow the list", () => {
    expect(pointFilters([P("core", "fact"), P("core", "fact")])).toEqual([]);
    expect(pointFilters([P("core", "fact"), P("supporting", "fact")])).toEqual(["all", "core"]);
    expect(pointFilters([P("core", "tactic"), P("supporting", "fact")])).toEqual(["all", "core", "tactic"]);
    expect(pointFilters([P("supporting", "tactic"), P("supporting", "fact")])).toEqual(["all", "tactic"]);
    expect(pointFilters([])).toEqual([]);
  });
  it("matches", () => {
    expect(matchesFilter(P("core", "fact"), "core")).toBe(true);
    expect(matchesFilter(P("trivia", "tactic"), "tactic")).toBe(true);
    expect(matchesFilter(P("trivia", "fact"), "tactic")).toBe(false);
    expect(matchesFilter(P("trivia", "fact"), "all")).toBe(true);
  });
  it("overlines", () => {
    expect(pointOverline(P("core", "principle"))).toBe("Key · Principle");
    expect(pointOverline(P("supporting", "tactic"))).toBe("Tactic");
    expect(pointOverline(P("supporting", "fact"))).toBeNull();
  });
  it("updates one point", () => {
    const out = updatePoint([P("core", "fact", 1), P("core", "fact", 2)], 2, { in_recall: true });
    expect(out.map((p) => p.in_recall)).toEqual([false, true]);
  });
});

describe("source tabs", () => {
  const base = { kind: "instagram", body_text: null, transcript_original: null, transcript_lang: null, transcript_en: null, screen_text: null, caption: null };
  it("lists what exists in reading order", () => {
    const t = sourceTabs({ ...base, transcript_original: "नमस्ते", transcript_lang: "hi", transcript_en: "hello", screen_text: "s", caption: "c" });
    expect(t.map((x) => x.label)).toEqual(["Transcript · Hindi", "English", "On screen", "Caption"]);
  });
  it("hides English when the transcript already is", () => {
    expect(sourceTabs({ ...base, transcript_original: "x", transcript_lang: "en", transcript_en: "x" }).map((x) => x.k)).toEqual(["tr"]);
  });
  it("names body text by source", () => {
    expect(sourceTabs({ ...base, kind: "web", body_text: "b" })[0].label).toBe("Article");
    expect(sourceTabs({ ...base, kind: "hn", body_text: "b" })[0].label).toBe("Post & comments");
  });
});

describe("misc", () => {
  it("entities are clean and unique", () => {
    expect(entitiesOf({ entities: ["Ashby", " ashby ", "", 3, "OpenAI"] })).toEqual(["Ashby", "OpenAI"]);
    expect(entitiesOf({ entities: "x" })).toEqual([]);
    expect(entitiesOf(undefined)).toEqual([]);
  });
  it("durations", () => {
    expect(fmtDuration(65.4)).toBe("1:05");
    expect(fmtDuration(3725)).toBe("1:02:05");
    expect(fmtDuration(0)).toBeNull();
    expect(fmtDuration(null)).toBeNull();
  });
  it("lang", () => {
    expect(langOf("नमस्ते दोस्तों")).toBe("hi");
    expect(langOf("hello")).toBeUndefined();
  });
  it("seed card only for the same id", () => {
    expect(seedCard({ card: { id: 4 } }, 4)).toEqual({ id: 4 });
    expect(seedCard({ card: { id: 4 } }, 5)).toBeNull();
    expect(seedCard(null, 5)).toBeNull();
  });
  it("top topics", () => {
    const a = { id: 1, name: "Career" }, b = { id: 2, name: "Business" };
    expect(topTopics([{ topics: [a] }, { topics: [a, b] }, { topics: [] }]).map((t) => [t.name, t.count])).toEqual([["Career", 2], ["Business", 1]]);
  });
  it("counts", () => {
    expect(savedCount(1)).toBe("1 save");
    expect(savedCount(3)).toBe("3 saves");
    expect(savedCount(null)).toBe("");
  });
});

describe("failed saves", () => {
  it("names where a failed save came from", () => {
    expect(placeholderTitle({ status: "failed", url: "https://www.reddit.com/r/x", kind: "reddit" }, "Reddit")).toBe("Saved from reddit.com");
    expect(placeholderTitle({ status: "failed", url: null, kind: "image" }, "Screenshot")).toBe("Saved from Screenshot");
    expect(placeholderTitle({ status: "processing", url: null, kind: "web" }, "Web")).toBe("Understanding this save…");
  });
  it("hostOf survives junk", () => {
    expect(hostOf("not a url")).toBe("");
    expect(hostOf(null)).toBe("");
  });
  it("maps codes to one plain line and strips the stage prefix", () => {
    expect(failedBody("reddit_key")).toMatch(/Reddit key/);
    expect(failedBody("unknown_code")).toBe(failedBody("processing"));
    expect(rawError("fetch failed: Reddit needs a key")).toBe("Reddit needs a key");
    expect(rawError("  ")).toBeNull();
  });
});
