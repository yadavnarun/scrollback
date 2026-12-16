import { describe, expect, it } from "vitest";
import type { InsightT, PracticeT } from "./api";
import { dateOverline, digestIsFresh, editionDek, isHindi, nextDueLabel, pastLabel, practiceSummary, resist } from "./today";
import { hasNotes, pipelineProgress, topInsights } from "./today-share";

const now = new Date("2026-12-02T15:00:00");

describe("today helpers", () => {
  it("formats the date overline", () => {
    expect(dateOverline(now)).toBe("WED · 2 DEC");
  });

  it("resists the pull and never exceeds the max", () => {
    expect(resist(-10)).toBe(0);
    expect(resist(40)).toBeGreaterThan(30);
    expect(resist(40)).toBeLessThan(40);
    expect(resist(10000)).toBeLessThanOrEqual(140);
    expect(resist(200)).toBeGreaterThan(resist(100));
  });

  it("describes the next recall", () => {
    expect(nextDueLabel(null, now)).toMatch(/Star/);
    expect(nextDueLabel("2026-12-03T09:00:00", now)).toBe("Next cards tomorrow");
    expect(nextDueLabel("2026-12-05T09:00:00", now)).toBe("Next cards on Saturday");
    expect(nextDueLabel("2026-12-20T09:00:00", now)).toBe("Next cards in 18 days");
  });

  it("labels resurfaced items", () => {
    expect(pastLabel("2025-12-02T10:00:00", true, now)).toBe("A year ago today");
    expect(pastLabel("2026-09-02T10:00:00", true, now)).toBe("3 months ago today");
    expect(pastLabel("2026-10-28T10:00:00", false, now)).toBe("5 weeks ago");
    expect(pastLabel("2026-01-10T10:00:00", false, now)).toBe("11 months ago");
    expect(pastLabel("2026-11-28T10:00:00", false, now)).toBe("4 days ago");
    expect(pastLabel("2026-11-24T10:00:00", false, now)).toBe("A week ago");
  });

  it("summarises practice", () => {
    const p = (id: number, status: PracticeT["status"]) => ({ id, status }) as PracticeT;
    const s = practiceSummary([p(1, "done"), p(2, "planned"), p(3, "planned"), p(4, "dropped")]);
    expect(s.current?.id).toBe(2);
    expect(s.more).toBe(1);
    expect(s.used).toBe(1);
    expect(practiceSummary([]).current).toBeNull();
  });

  it("decides whether the digest is fresh", () => {
    const d = { id: 5, week_start: "2026-11-23", item_count: 9, created_at: "2026-11-30T08:00:00Z" };
    const t = new Date("2026-12-02T08:00:00Z").getTime();
    expect(digestIsFresh(d, null, t)).toBe(true);
    expect(digestIsFresh(d, "5", t)).toBe(false);
    expect(digestIsFresh(d, null, t + 9 * 86400000)).toBe(false);
    expect(digestIsFresh(null, null, t)).toBe(false);
  });

  it("detects Devanagari", () => {
    expect(isHindi("नमस्ते दुनिया")).toBe(true);
    expect(isHindi("hello")).toBe(false);
  });
});

describe("share helpers", () => {
  it("maps pipeline steps to progress", () => {
    expect(pipelineProgress("queued", null).frac).toBeLessThan(0.1);
    const a = pipelineProgress("processing", "transcribe"), b = pipelineProgress("processing", "understand");
    expect(a.label).toBe("Transcribing");
    expect(b.frac).toBeGreaterThan(a.frac);
    expect(pipelineProgress("processing", "weird").label).toBe("Fetching");
    expect(pipelineProgress("ready", null)).toEqual({ label: "Understood", frac: 1 });
    // notes come before the edit analysis now: progress never runs backwards after them
    const u = pipelineProgress("processing", "understand"), c = pipelineProgress("processing", "craft");
    expect(c.frac).toBeGreaterThan(u.frac);
    expect(pipelineProgress("processing", "index").frac).toBeGreaterThan(c.frac);
  });

  it("shows the result as soon as notes exist, not only when ready", () => {
    const pt = { id: 1, importance: "core", text: "x" } as InsightT;
    expect(hasNotes(null)).toBe(false);
    expect(hasNotes({ status: "processing", summary: null, insights: [] })).toBe(false);
    expect(hasNotes({ status: "processing", summary: "A summary", insights: [] })).toBe(true);
    expect(hasNotes({ status: "processing", summary: "  ", insights: [pt] })).toBe(true);
    expect(hasNotes({ status: "ready", summary: null, insights: [] })).toBe(true);
    expect(hasNotes({ status: "failed", summary: "A summary", insights: [pt] })).toBe(false);
    expect(hasNotes({ status: "queued", summary: "old", insights: [pt] })).toBe(false);
  });

  it("picks core insights first", () => {
    const mk = (id: number, importance: InsightT["importance"]) => ({ id, importance, text: String(id) }) as InsightT;
    const out = topInsights([mk(1, "trivia"), mk(2, "supporting"), mk(3, "core"), mk(4, "core"), mk(5, "core"), mk(6, "core")]);
    expect(out.map((i) => i.id)).toEqual([3, 4, 5]);
    expect(topInsights([mk(1, "trivia"), mk(2, "supporting")]).map((i) => i.id)).toEqual([2, 1]);
  });

  it("writes the edition line from what's waiting", () => {
    const base = { recall: { due: 0, next_due_at: null, total: 0 }, just_understood: [], connection: null, past: [] };
    expect(editionDek(base)).toBe("A quiet one. Everything's filed.");
    expect(editionDek({ ...base, recall: { ...base.recall, due: 1 } })).toBe("1 card to recall.");
    expect(editionDek({ ...base, recall: { ...base.recall, due: 5 }, just_understood: [{}, {}] as never, connection: {} as never }))
      .toBe("5 cards to recall, 2 new things understood and a connection you didn't see coming.");
  });
});

