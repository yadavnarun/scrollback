import { describe, expect, it } from "vitest";
import { buildSuggestions, chunkSpans, citedSources } from "./ask";

describe("buildSuggestions", () => {
  it("uses the biggest topic and the latest ready save", () => {
    const s = buildSuggestions(
      [{ name: "History", count: 3 }, { name: "Psychology", count: 9 }],
      [{ title: null, source_title: null, status: "processing" }, { title: "Why Rome fell", source_title: null, status: "ready" }],
    );
    expect(s.map((x) => x.q)).toEqual([
      "What have I learned about psychology?",
      "What's the big idea in “Why Rome fell”?",
      "What hooks have I saved?",
      "Ideas for my next video from this week's saves",
    ]);
    expect(s[0].hue).toBe("Psychology");
  });
  it("falls back gracefully with an empty library", () => {
    expect(buildSuggestions([], []).map((x) => x.q)).toEqual(["What hooks have I saved?", "Ideas for my next video from this week's saves"]);
  });
  it("shortens long titles", () => {
    const s = buildSuggestions([], [{ title: "x".repeat(100), source_title: null, status: "ready" }]);
    expect(s[0].q.length).toBeLessThan(90);
  });
});

describe("chunkSpans", () => {
  it("splits at token boundaries with stable keys and marks new spans", () => {
    const content = "Hello world, again";
    const bounds = [0, 5, 11, 13];
    expect(chunkSpans(content, 0, bounds, 11)).toEqual([
      { key: 0, text: "Hello", fresh: false },
      { key: 5, text: " world", fresh: false },
      { key: 11, text: ", ", fresh: true },
      { key: 13, text: "again", fresh: true },
    ]);
  });
  it("handles a piece that starts mid-chunk", () => {
    expect(chunkSpans("world", 6, [0, 5, 11], 99)).toEqual([{ key: 6, text: "world", fresh: false }]);
  });
});

describe("citedSources", () => {
  const cs = [1, 2, 3].map((n) => ({ n, reel_id: n, title: `S${n}`, creator_handle: null, thumb_url: null }));
  it("keeps only the sources the answer cites", () => {
    expect(citedSources("Hooks matter [2]. Also [3][2].", cs).map((c) => c.n)).toEqual([2, 3]);
  });
  it("keeps everything when the answer cites nothing", () => {
    expect(citedSources("No idea.", cs)).toHaveLength(3);
  });
});
