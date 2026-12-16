import { describe, expect, it } from "vitest";
import { documentFacts, entitiesOf, failedBody, fmtBytes, fmtDuration, fmtPublished, originName, splitPages, hostOf, langOf, placeholderTitle, rawError, matchesFilter, momentUrl, pointFilters, pointOverline, savedCount, seedCard, sourceTabs, topTopics, updatePoint } from "./item";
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
    expect(failedBody("ai_setup")).toBe("Scrollback has no working AI key, so it couldn't understand this save. Add your provider's key in .env (Docker) or backend/.env (Mac), restart, then tap Retry.");
    expect(failedBody("ig_login")).toMatch(/^Instagram only shares reels with signed-in accounts\..*Settings › Instagram, then tap Retry\.$/);
    expect(rawError("fetch failed: Reddit needs a key")).toBe("Reddit needs a key");
    expect(rawError("  ")).toBeNull();
  });
});

describe("documents", () => {
  it("cuts body text at [Page N] markers", () => {
    expect(splitPages("intro\n[Page 1]\nfirst\npage\n\n[Page 2]\nsecond\n")).toEqual([
      { page: null, text: "intro" }, { page: 1, text: "first\npage" }, { page: 2, text: "second" },
    ]);
    expect(splitPages("no markers here")).toEqual([{ page: null, text: "no markers here" }]);
    expect(splitPages("[Page 1]\n\n[Page 2]\ntext")).toEqual([{ page: 2, text: "text" }]);
    expect(splitPages("see [Page 3] inline")).toEqual([{ page: null, text: "see [Page 3] inline" }]);
  });
  it("formats sizes and dates", () => {
    expect(fmtBytes(null)).toBeNull();
    expect(fmtBytes(512)).toBe("512 B");
    expect(fmtBytes(840 * 1024)).toBe("840 KB");
    expect(fmtBytes(2.4 * 1024 * 1024)).toBe("2.4 MB");
    expect(fmtPublished("2021")).toBe("2021");
    expect(fmtPublished("2021-03")).toBe("Mar 2021");
    expect(fmtPublished("2021-03-04")).toBe("4 Mar 2021");
    expect(fmtPublished("2021-03-04T10:00:00Z")).toBe("4 Mar 2021");
    expect(fmtPublished("soon")).toBeNull();
    expect(fmtPublished(null)).toBeNull();
  });
  it("lists the facts it has", () => {
    const d = { format: "pdf", label: "PDF", mime: "application/pdf", pages: 12, words: 4321, author: " Ada ", doc_title: null,
      published: "2020-01-02", size_bytes: 1048576 * 3, filename: "a.pdf", url: "/media/1/document", origin: "upload" as const };
    expect(documentFacts(d)).toEqual([
      { label: "Type", value: "PDF" }, { label: "Pages", value: "12" }, { label: "Words", value: "4,321" },
      { label: "Author", value: "Ada" }, { label: "Published", value: "2 Jan 2020" }, { label: "Size", value: "3.0 MB" },
    ]);
    expect(documentFacts({ ...d, pages: null, words: null, author: null, published: null, size_bytes: null })).toEqual([{ label: "Type", value: "PDF" }]);
  });
  it("names where the original lives", () => {
    expect(originName({ kind: "document", url: "https://www.arxiv.org/pdf/1" }, "Document")).toBe("arxiv.org");
    expect(originName({ kind: "audio", url: null }, "Audio")).toBe("the web");
    expect(originName({ kind: "youtube", url: "https://youtu.be/x" }, "YouTube")).toBe("YouTube");
  });
  it("labels a document's text tab", () => {
    const base = { body_text: "x", transcript_original: null, transcript_lang: null, transcript_en: null, screen_text: null, caption: null };
    expect(sourceTabs({ ...base, kind: "document" })[0].label).toBe("Full text");
    expect(sourceTabs({ ...base, kind: "web" })[0].label).toBe("Article");
  });
});

describe("momentUrl", () => {
  it("links YouTube to the moment", () => {
    expect(momentUrl("https://www.youtube.com/watch?v=abc", 105.7)).toBe("https://www.youtube.com/watch?v=abc&t=105s");
    expect(momentUrl("https://youtu.be/abc?t=3", 60)).toBe("https://youtu.be/abc?t=60s");
  });
  it("gives nothing for other hosts or bad urls", () => {
    expect(momentUrl("https://zeroadbudget.fm/41", 60)).toBeNull();
    expect(momentUrl("not a url", 60)).toBeNull();
    expect(momentUrl(null, 60)).toBeNull();
  });
});
