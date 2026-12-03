import { describe, expect, it } from "vitest";
import { clearRun, RUN_TTL, runPending, startRun } from "./browse";

function mem() {
  const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
}

describe("background write-up runs", () => {
  it("stays busy until the stamp moves on", () => {
    const s = mem();
    expect(runPending("topic-1", null, 0, s)).toBe(false);
    startRun("topic-1", "2026-12-01T00:00:00Z", 1000, s);
    expect(runPending("topic-1", "2026-12-01T00:00:00Z", 2000, s)).toBe(true);
    expect(runPending("topic-1", "2026-12-03T00:00:00Z", 3000, s)).toBe(false);
    expect(runPending("topic-1", "2026-12-01T00:00:00Z", 4000, s)).toBe(false); // cleared
  });
  it("first write (null stamp) finishes when a stamp appears", () => {
    const s = mem();
    startRun("creator-2", null, 0, s);
    expect(runPending("creator-2", null, 10, s)).toBe(true);
    expect(runPending("creator-2", "2026-12-03T00:00:00Z", 20, s)).toBe(false);
  });
  it("gives up after the TTL", () => {
    const s = mem();
    startRun("topic-3", null, 0, s);
    expect(runPending("topic-3", null, RUN_TTL + 1, s)).toBe(false);
  });
  it("can be cleared when the run fails to start", () => {
    const s = mem();
    startRun("topic-4", null, 0, s);
    clearRun("topic-4", s);
    expect(runPending("topic-4", null, 10, s)).toBe(false);
  });
  it("keys are independent", () => {
    const s = mem();
    startRun("topic-1", null, 0, s);
    expect(runPending("topic-2", null, 10, s)).toBe(false);
  });
});
