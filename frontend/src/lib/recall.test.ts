import { describe, expect, it, vi } from "vitest";
import { dragIntent, fmtInterval, GradeQueue, inWords, keepCompounds, nextInterval, releaseVelocity, swipeGrade, streakAfter, streakLabel, pendingGrades, replayPendingGrades } from "./recall";

describe("nextInterval mirrors the backend scheduler", () => {
  it("new cards", () => {
    expect(nextInterval("good", 0)).toBe(1);
    expect(nextInterval("fuzzy", 0)).toBe(1);
    expect(nextInterval("forgot", 0)).toBe(1);
  });
  it("matured cards", () => {
    expect(nextInterval("good", 1)).toBe(3);
    expect(nextInterval("good", 3, 2.5)).toBe(7.5);
    expect(nextInterval("fuzzy", 3, 2.5)).toBe(3.6);
    expect(nextInterval("fuzzy", 1, 2.5)).toBe(1.2);
    expect(nextInterval("forgot", 30)).toBe(1);
  });
  it("formats", () => {
    expect([1, 3.6, 7.5, 20, 90, 400].map(fmtInterval)).toEqual(["1d", "4d", "8d", "3w", "3mo", "1y"]);
    expect(inWords(1)).toBe("tomorrow");
    expect(inWords(7.5)).toBe("in 8 days");
  });
});

describe("swipe", () => {
  it("commits past the distance threshold in each direction", () => {
    expect(swipeGrade(100, 10)).toBe("good");
    expect(swipeGrade(-100, 10)).toBe("forgot");
    expect(swipeGrade(5, -110)).toBe("fuzzy");
  });
  it("springs back on short drags and on downward drags", () => {
    expect(swipeGrade(60, 0)).toBeNull();
    expect(swipeGrade(0, -60)).toBeNull();
    expect(swipeGrade(0, 200)).toBeNull();
  });
  it("a fast flick commits early, but not a twitch", () => {
    expect(swipeGrade(40, 0, 0.8, 0)).toBe("good");
    expect(swipeGrade(-40, 0, -0.8, 0)).toBe("forgot");
    expect(swipeGrade(0, -40, 0, -0.9)).toBe("fuzzy");
    expect(swipeGrade(10, 0, 2, 0)).toBeNull();
    expect(swipeGrade(40, 0, -0.8, 0)).toBeNull(); // flicking back towards the centre
  });
  it("intent tracks the dominant axis", () => {
    expect(dragIntent(3, 2).grade).toBeNull();
    expect(dragIntent(48, 10)).toEqual({ grade: "good", strength: 0.5 });
    expect(dragIntent(-200, 0)).toEqual({ grade: "forgot", strength: 1 });
    expect(dragIntent(0, -48).grade).toBe("fuzzy");
    expect(dragIntent(0, 48).grade).toBeNull();
  });
  it("velocity uses the recent samples", () => {
    const s = [{ x: 0, y: 0, t: 0 }, { x: 10, y: 0, t: 100 }, { x: 30, y: 0, t: 160 }, { x: 70, y: 0, t: 200 }];
    expect(releaseVelocity(s).vx).toBeCloseTo(60 / 100);
    expect(releaseVelocity([{ x: 0, y: 0, t: 0 }])).toEqual({ vx: 0, vy: 0 });
  });
});

describe("GradeQueue", () => {
  const setup = () => {
    vi.useFakeTimers();
    const sent: [number, string][] = [];
    const fails: number[] = [];
    const q = new GradeQueue<number>(
      async (id, g) => { sent.push([id, g]); if (id === 99) throw new Error("x"); },
      (id) => fails.push(id), 4000);
    return { q, sent, fails };
  };

  it("sends after the undo window", async () => {
    const { q, sent } = setup();
    q.push(1, "good");
    expect(sent).toEqual([]);
    vi.advanceTimersByTime(4000);
    expect(sent).toEqual([[1, "good"]]);
    vi.useRealTimers();
  });

  it("undo hands the grade back without sending", () => {
    const { q, sent } = setup();
    q.push(1, "fuzzy");
    expect(q.undo()).toEqual({ item: 1, grade: "fuzzy" });
    vi.advanceTimersByTime(10000);
    expect(sent).toEqual([]);
    expect(q.undo()).toBeNull();
    vi.useRealTimers();
  });

  it("the next grade sends the held one first; flush sends now", () => {
    const { q, sent } = setup();
    q.push(1, "good");
    q.push(2, "forgot");
    expect(sent).toEqual([[1, "good"]]);
    q.flush();
    expect(sent).toEqual([[1, "good"], [2, "forgot"]]);
    expect(q.pending).toBeNull();
    vi.useRealTimers();
  });

  it("reports failures", async () => {
    const { q, fails } = setup();
    q.push(99, "good");
    q.flush();
    await Promise.resolve(); await Promise.resolve();
    expect(fails).toEqual([99]);
    vi.useRealTimers();
  });
});

describe("keepCompounds", () => {
  it("joins hyphenated compounds with a non-breaking hyphen", () => {
    expect(keepCompounds("the 3-second hook, on-screen")).toBe("the 3‑second hook, on‑screen");
  });
  it("leaves dashes and spaced hyphens alone", () => {
    expect(keepCompounds("a - b — c -d")).toBe("a - b — c -d");
  });
});

describe("streak", () => {
  it("counts today once something is answered", () => {
    expect(streakAfter({ days: 4, today: false }, 3)).toBe(5);
    expect(streakAfter({ days: 5, today: true }, 3)).toBe(5);
    expect(streakAfter({ days: 4, today: false }, 0)).toBe(4);
    expect(streakAfter(undefined, 2)).toBe(1);
  });
  it("words it", () => {
    expect(streakLabel(0)).toBeNull();
    expect(streakLabel(1)).toBe("Day 1 of a streak");
    expect(streakLabel(12)).toBe("12-day streak");
  });
});

describe("answers are written down until the server has them", () => {
  const store = () => {
    const m = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => m.set(k, v), removeItem: (k: string) => m.delete(k) });
    return m;
  };
  const journal = { add: (id: number, grade: "good" | "fuzzy" | "forgot", at: string) => pendingGrades.add({ id, grade, at }),
    remove: (id: number, at: string) => pendingGrades.remove({ id, at }) };

  it("keeps an answer through the undo window and clears it once sent", async () => {
    store(); vi.useFakeTimers();
    const q = new GradeQueue<number>(async () => {}, () => {}, 4000, undefined, journal);
    q.push(7, "good");
    expect(pendingGrades.list().map((p) => [p.id, p.grade])).toEqual([[7, "good"]]);  // a closed page still has it
    vi.advanceTimersByTime(4000);
    await Promise.resolve(); await Promise.resolve();
    expect(pendingGrades.list()).toEqual([]);
    vi.useRealTimers(); vi.unstubAllGlobals();
  });

  it("forgets an undone answer and keeps a failed one", async () => {
    store(); vi.useFakeTimers();
    const q = new GradeQueue<number>(async () => { throw new Error("offline"); }, () => {}, 4000, undefined, journal);
    q.push(1, "fuzzy"); q.undo();
    expect(pendingGrades.list()).toEqual([]);
    q.push(2, "forgot"); q.flush();
    await Promise.resolve(); await Promise.resolve();
    expect(pendingGrades.list().map((p) => p.id)).toEqual([2]);
    vi.useRealTimers(); vi.unstubAllGlobals();
  });

  it("replays leftovers, keeping ones that still fail and dropping cards that are gone", async () => {
    store();
    pendingGrades.add({ id: 1, grade: "good", at: "2026-12-17T08:00:00Z" });
    pendingGrades.add({ id: 2, grade: "good", at: "2026-12-17T08:00:05Z" });
    pendingGrades.add({ id: 3, grade: "fuzzy", at: "2026-12-17T08:00:09Z" });
    const seen: [number, string][] = [];
    const n = await replayPendingGrades(async (id, _g, at) => {
      seen.push([id, at]);
      if (id === 2) throw Object.assign(new Error("gone"), { status: 404 });
      if (id === 3) throw new Error("offline");
    });
    expect(n).toBe(1);
    expect(seen.map(([id]) => id)).toEqual([1, 2, 3]);
    expect(pendingGrades.list().map((p) => p.id)).toEqual([3]);
    vi.unstubAllGlobals();
  });

  it("counts only grades the server applied, not re-sends it already had", async () => {
    store();
    pendingGrades.add({ id: 1, grade: "good", at: "2026-12-17T08:00:00Z" });
    pendingGrades.add({ id: 2, grade: "good", at: "2026-12-17T08:00:05Z" });
    const n = await replayPendingGrades(async (id) => ({ duplicate: id === 1 }));
    expect(n).toBe(1);
    expect(pendingGrades.list()).toEqual([]);
    vi.unstubAllGlobals();
  });

  it("keeps each signed-in user's answers apart, and hands the old shared list to the first", () => {
    const m = store();
    m.set("scrollback.recall-pending", JSON.stringify([{ id: 9, grade: "good", at: "2026-12-16T08:00:00Z" }]));
    pendingGrades.forUser(1);
    expect(pendingGrades.list().map((p) => p.id)).toEqual([9]);
    pendingGrades.add({ id: 10, grade: "fuzzy", at: "2026-12-17T08:00:00Z" });
    pendingGrades.forUser(2);
    expect(pendingGrades.list()).toEqual([]);
    pendingGrades.forUser(1);
    expect(pendingGrades.list().map((p) => p.id)).toEqual([9, 10]);
    expect(m.has("scrollback.recall-pending")).toBe(false);
    vi.unstubAllGlobals();
  });
});
