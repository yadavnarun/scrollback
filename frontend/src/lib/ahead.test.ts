import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { createAhead, mayLoadAhead } from "./ahead";

const tick = () => new Promise((r) => setTimeout(r, 0));

describe("loading saves ahead of the tap", () => {
  it("fetches two at a time, once each, and drops what scrolled away", async () => {
    const asked: number[] = [], finish: (() => void)[] = [];
    const a = createAhead(new QueryClient(), (id) => { asked.push(id); return new Promise((r) => finish.push(() => r({ id }))); }, () => true);
    [1, 2, 3, 4].forEach((id) => a.want(id));
    a.forget(3);
    await tick();
    expect(asked).toEqual([1, 2]);
    finish.forEach((f) => f());
    await tick(); await tick();
    expect(asked).toEqual([1, 2, 4]);
    a.want(1);
    await tick();
    expect(asked).toEqual([1, 2, 4]); // still fresh
  });

  it("a tap doesn't wait its turn, and a failed fetch doesn't block the rest", async () => {
    const asked: number[] = [];
    const a = createAhead(new QueryClient(), (id) => { asked.push(id); return id < 3 ? Promise.reject(new Error("x")) : new Promise(() => {}); }, () => true);
    [1, 2, 3, 4, 5].forEach((id) => a.want(id));
    a.now(5);
    await tick(); await tick();
    expect(asked.slice(0, 3)).toEqual([1, 2, 5]);
    expect(asked).toContain(4);
    expect(asked.filter((x) => x === 5)).toHaveLength(1);
  });

  it("marks a save as only fetched ahead until it is opened", async () => {
    const qc = new QueryClient();
    createAhead(qc, async (id) => ({ id }), () => true).now(7);
    await tick(); await tick();
    const q = qc.getQueryCache().find({ queryKey: ["reel", 7] })!;
    expect(q.meta?.ahead).toBe(true);
    const stop = new QueryObserver(qc, { queryKey: ["reel", 7], queryFn: async () => ({ id: 7 }) }).subscribe(() => {});
    expect(q.meta?.ahead).toBeUndefined();
    stop();
  });

  it("stays quiet on data saver, 2G and offline", () => {
    expect(mayLoadAhead(undefined)).toBe(true);
    expect(mayLoadAhead({ effectiveType: "4g" })).toBe(true);
    expect(mayLoadAhead({ saveData: true })).toBe(false);
    expect(mayLoadAhead({ effectiveType: "slow-2g" })).toBe(false);
    expect(mayLoadAhead(undefined, false)).toBe(false);
  });
});
