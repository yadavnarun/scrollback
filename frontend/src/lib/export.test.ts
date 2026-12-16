import { describe, expect, it } from "vitest";
import type { Citation, InsightT } from "./api";
import { answerText, itemNotes, plainText } from "./export";

const pt = (id: number, text: string, extra: Partial<InsightT> = {}): InsightT => ({
  id, text, importance: "core", in_recall: false, kind: "fact", try_it: null, practicing: false, at_s: null, ...extra });

describe("itemNotes", () => {
  it("lists points with their moments and tries, skipping ones marked not useful", () => {
    const text = itemNotes({
      title: "Ep. 41", url: "https://zeroadbudget.fm/41", summary: "An interview.",
      insights: [pt(1, "Answer questions.", { at_s: 318, kind: "tactic", try_it: "Answer one this week." }),
        pt(2, "Noise.", { feedback: "not_useful" }), pt(3, "Track WAU.", { at_s: 2430 })],
      techniques: [{ name: "Speed ramp", how_to: "Ramp to 20%." }, { name: "J-cut" }],
    });
    expect(text).toBe([
      "Ep. 41", "https://zeroadbudget.fm/41", "", "An interview.", "",
      "Key points", "1. Answer questions. (5:18)", "   Try it: Answer one this week.", "2. Track WAU. (40:30)", "",
      "How it was made", "- Speed ramp: Ramp to 20%.", "- J-cut",
    ].join("\n"));
  });
  it("copes with a bare item", () => {
    expect(itemNotes({ title: null, url: null, summary: null, insights: [] })).toBe("");
  });
});

describe("plainText", () => {
  it("drops markdown markers but keeps the words", () => {
    expect(plainText("## Plan\n**Lead with value.** Then *pitch* last.\n* one\n[docs](https://x.dev)"))
      .toBe("Plan\nLead with value. Then pitch last.\n- one\ndocs (https://x.dev)");
  });
  it("leaves snake_case and maths alone", () => {
    expect(plainText("use max_colors and 2 * 3")).toBe("use max_colors and 2 * 3");
  });
});

describe("answerText", () => {
  const cites: Citation[] = [
    { n: 1, reel_id: 2, title: "Ep. 41", creator_handle: "zeroadbudget.fm", thumb_url: null },
    { n: 2, reel_id: 7, title: "One Reddit comment", creator_handle: "@r/startups", thumb_url: null },
    { n: 3, reel_id: 9, title: "Unused", creator_handle: null, thumb_url: null },
  ];
  it("keeps the question, the answer and only the cited saves", () => {
    expect(answerText("First users?", "**Answer threads** [1], like this [2].", cites)).toBe(
      "First users?\n\nAnswer threads [1], like this [2].\n\nFrom my saves:\n[1] Ep. 41 (@zeroadbudget.fm)\n[2] One Reddit comment (@r/startups)");
  });
});
