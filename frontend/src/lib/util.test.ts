import { describe, expect, it } from "vitest";
import { extractShareUrl, splitCitations, SSEParser, timeAgo } from "./util";

describe("extractShareUrl", () => {
  it("prefers the url field", () => {
    expect(extractShareUrl({ url: "https://www.instagram.com/reel/A/", text: "x" })).toBe("https://www.instagram.com/reel/A/");
  });
  it("finds an instagram url inside text", () => {
    expect(extractShareUrl({ text: "Look at this! https://www.instagram.com/reel/ABC/?igsh=zz cool" }))
      .toBe("https://www.instagram.com/reel/ABC/?igsh=zz");
  });
  it("falls back to the raw text", () => {
    expect(extractShareUrl({ title: "hello" })).toBe("hello");
  });
  it("returns empty when nothing shared", () => {
    expect(extractShareUrl({})).toBe("");
  });
});

describe("splitCitations", () => {
  it("splits text and citation numbers", () => {
    expect(splitCitations("Losses hurt [1][2]. Gains less [3]")).toEqual([
      { text: "Losses hurt " }, { n: 1 }, { n: 2 }, { text: ". Gains less " }, { n: 3 },
    ]);
  });
  it("keeps non-numeric brackets as text", () => {
    expect(splitCitations("see [note]")).toEqual([{ text: "see [note]" }]);
  });
});

describe("SSEParser", () => {
  it("handles events split across chunks", () => {
    const out: Array<[string, unknown]> = [];
    const p = new SSEParser((e, d) => out.push([e, d]));
    p.push('event: meta\ndata: {"a":');
    p.push('1}\n\nevent: token\ndata: "hi"\n\nevent: to');
    p.push('ken\ndata: " there"\n\n');
    expect(out).toEqual([["meta", { a: 1 }], ["token", "hi"], ["token", " there"]]);
  });
});

describe("timeAgo", () => {
  it("formats recent times", () => {
    const now = new Date("2026-12-02T12:00:00Z").getTime();
    expect(timeAgo("2026-12-02T11:59:30Z", now)).toBe("just now");
    expect(timeAgo("2026-12-02T10:00:00Z", now)).toBe("2h ago");
    expect(timeAgo("2026-11-29T12:00:00Z", now)).toBe("3d ago");
  });
});
