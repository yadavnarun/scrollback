import { describe, expect, it } from "vitest";
import { about, estimateLine, isActive, kindBreakdown, previewHeadline, progressLine, progressPercent, skippedLine, type Estimate } from "./imports";

const counts = (n: number, have = 0) => ({ new: n, have, server: 0, examples: [] });

describe("preview wording", () => {
  it("says what was found and what's new", () => {
    expect(previewHeadline({ links: 412, new: 380, have: 32, server: 0 })).toBe("Found 412 links: 380 new, 32 already saved");
    expect(previewHeadline({ links: 1, new: 1, have: 0, server: 0 })).toBe("Found 1 link: 1 new");
    expect(previewHeadline({ links: 3, new: 1, have: 0, server: 2 })).toBe("Found 3 links: 1 new, 2 already on this server");
    expect(previewHeadline({ links: 0, new: 0, have: 0, server: 0 })).toBe("No links we can save in that");
  });
  it("breaks new links down by kind, biggest first", () => {
    expect(kindBreakdown({ web: counts(52), instagram: counts(300), youtube: counts(60), x: counts(0, 3) }))
      .toBe("Instagram 300 · YouTube 60 · Web 52");
  });
  it("explains what was left out", () => {
    expect(skippedLine({})).toBe("");
    expect(skippedLine({ repeats: 2, profiles: 1, private: 3, unsupported: 1 }))
      .toBe("Left out: 2 repeats, 1 profile or channel link (follow those instead), 3 local-network links, 1 link Scrollback can't open.");
  });
});

describe("estimate", () => {
  const e: Estimate = { saves: 412, full: 4123, without_research: 1980, quick: 0, per_save: 10, research_mode: "auto", research_daily_limit: 40 };
  it("rounds the way people talk", () => {
    expect(about(4123)).toBe("~4,100");
    expect(about(87)).toBe("~90");
    expect(about(7)).toBe("7");
  });
  it("mentions manual research only when it would change the number", () => {
    expect(estimateLine(e)).toBe("~4,100 AI calls (about 10 per save). With Deeper research set to manual: ~2,000.");
    expect(estimateLine({ ...e, research_mode: "manual", full: 1980 })).toBe("~2,000 AI calls (about 10 per save).");
    expect(estimateLine({ ...e, saves: 0 })).toBe("Nothing new to process.");
  });
});

describe("progress", () => {
  it("reads like the spec", () => {
    expect(progressLine({ imported: 312, ready: 40, waiting: 272, processing: 0, failed: 0 })).toBe("312 imported · 40 ready · 272 waiting");
    expect(progressLine({ imported: 10, ready: 5, waiting: 2, processing: 1, failed: 2 })).toBe("10 imported · 5 ready · 1 in progress · 2 waiting · 2 failed");
  });
  it("counts failed items as finished", () => {
    expect(progressPercent({ imported: 10, ready: 4, failed: 1 })).toBe(50);
    expect(progressPercent({ imported: 0, ready: 0, failed: 0 })).toBe(100);
  });
  it("polls only while something is moving", () => {
    expect(isActive({ status: "running", waiting: 1, processing: 0 })).toBe(true);
    expect(isActive({ status: "paused", waiting: 5, processing: 0 })).toBe(false);
    expect(isActive({ status: "running", waiting: 0, processing: 0 })).toBe(false);
  });
});
