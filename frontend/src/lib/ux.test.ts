import { describe, expect, it } from "vitest";
import { COOKIES_HELP, errorAction, ERROR_TITLE, groupByDay, topicColor, TOPIC_COLORS } from "./ux";

describe("groupByDay", () => {
  const now = new Date("2026-12-02T15:00:00");
  it("labels today, yesterday and older dates", () => {
    const items = [
      { id: 1, created_at: "2026-12-02T10:00:00" },
      { id: 2, created_at: "2026-12-02T01:00:00" },
      { id: 3, created_at: "2026-12-01T20:00:00" },
      { id: 4, created_at: "2026-11-25T09:00:00" },
    ];
    const g = groupByDay(items, now);
    expect(g.map((x) => [x.label, x.items.map((i) => i.id)])).toEqual([
      ["Today", [1, 2]], ["Yesterday", [3]], ["Wed 25 Nov", [4]],
    ]);
  });
});

describe("topicColor", () => {
  it("is stable and from the fixed palette", () => {
    expect(topicColor("Psychology")).toBe(topicColor("Psychology"));
    expect(TOPIC_COLORS).toContain(topicColor("History"));
  });
});

describe("errorAction", () => {
  it("maps codes to fixes", () => {
    expect(errorAction("ig_login")?.to).toBe("/settings#instagram");
    expect(errorAction("reddit_key")?.label).toMatch(/Reddit/);
    expect(errorAction("gone")?.label).toBe("Delete");
    expect(errorAction(null)).toBeNull();
  });
  it("sends AI set-up failures to Settings › AI, not to a retry that can't work", () => {
    expect(errorAction("ai_setup")).toEqual({ label: "Fix AI settings", to: "/settings#ai" });
    expect(ERROR_TITLE.ai_setup).toBe("AI isn't set up");
    expect(errorAction("ai")?.action).toBe("retry");
  });
  it("links the cookies how-to in the README", () => {
    expect(COOKIES_HELP).toBe("https://github.com/yadavnarun/scrollback#instagram-downloads-cookies");
  });
});

import { fmtTime } from "./ux";
describe("fmtTime", () => {
  it("formats seconds", () => {
    expect(fmtTime(0)).toBe("0:00");
    expect(fmtTime(72.4)).toBe("1:12");
    expect(fmtTime(3725)).toBe("1:02:05");
  });
});

import { allocateHues, TOPIC_HUE_SET } from "./ux";
describe("allocateHues", () => {
  const names = ["AI & Dev Tools", "Startups", "Content Creation", "Design", "Productivity", "Cooking", "Science", "Health", "Money"];
  it("gives up to 9 topics 9 different hues, never coral", () => {
    const m = allocateHues(names);
    expect(new Set(Object.values(m)).size).toBe(9);
    expect(Object.values(m)).not.toContain("coral");
  });
  it("is stable: earlier topics keep their hue when new ones arrive", () => {
    const a = allocateHues(names.slice(0, 5));
    const b = allocateHues(names, a);
    for (const k of Object.keys(a)) expect(b[k]).toBe(a[k]);
    const c = allocateHues([...names, "Video Editing"], b);
    for (const k of Object.keys(b)) expect(c[k]).toBe(b[k]);
    expect(TOPIC_HUE_SET).toContain(c["video editing"]);
  });
  it("repairs collisions once a hue is free again", () => {
    const m = allocateHues(["a", "b"], { a: "sky", b: "sky" });
    expect(m.a).toBe("sky");
    expect(m.b).not.toBe("sky");
  });
});
describe("allocateHues sharing", () => {
  it("when hues run out, the double goes to small topics", () => {
    const names = ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"];
    const w = { a: 9, b: 1, c: 1, d: 1, e: 1, f: 1, g: 1, h: 1, i: 1, j: 1 };
    const m = allocateHues(names, {}, undefined, w);
    expect(Object.values(m).filter((h) => h === m.a).length).toBe(1);
  });
});
