import { describe, expect, it } from "vitest";
import { createTracker, dwellClock, type TrackEvent } from "./track";

function harness(opts: { beaconOk?: boolean; failSend?: boolean } = {}) {
  const sent: TrackEvent[][] = [], beaconed: TrackEvent[][] = [];
  let timers: (() => void)[] = [];
  const t = createTracker({
    send: async (e) => { sent.push(e); if (opts.failSend) throw new Error("offline"); },
    beacon: (e) => { beaconed.push(e); return opts.beaconOk ?? true; },
    batch: 3, cap: 5, delayMs: 1000,
    setTimer: (fn) => { timers.push(fn); return timers.length; },
    clearTimer: () => { timers = []; },
  });
  const tick = () => { const fns = timers; timers = []; fns.forEach((f) => f()); };
  return { t, sent, beaconed, tick, timers: () => timers.length };
}

const ev = (n: number): TrackEvent => ({ kind: "item_open", reel_id: n });

describe("tracker batching", () => {
  it("queues without sending, then sends one batch when the timer fires", () => {
    const h = harness();
    h.t.track(ev(1)); h.t.track(ev(2));
    expect(h.sent).toEqual([]);
    expect(h.timers()).toBe(1);   // one timer for the batch, not one per event
    h.tick();
    expect(h.sent).toEqual([[ev(1), ev(2)]]);
    expect(h.t.pending()).toBe(0);
  });

  it("flushes immediately once a batch is full", () => {
    const h = harness();
    [1, 2, 3].forEach((n) => h.t.track(ev(n)));
    expect(h.sent).toEqual([[ev(1), ev(2), ev(3)]]);
    expect(h.timers()).toBe(0);
  });

  it("uses the beacon when the page hides, after letting open measurements record", () => {
    const h = harness();
    h.t.onHide(() => h.t.track({ kind: "item_dwell", reel_id: 9, data: { seconds: 40 } }));
    h.t.track(ev(1));
    h.t.flushOnHide();
    expect(h.beaconed).toEqual([[ev(1), { kind: "item_dwell", reel_id: 9, data: { seconds: 40 } }]]);
    expect(h.sent).toEqual([]);
  });

  it("falls back to a normal request when the beacon is refused", () => {
    const h = harness({ beaconOk: false });
    h.t.track(ev(1)); h.t.flushOnHide();
    expect(h.sent).toEqual([[ev(1)]]);
  });

  it("ignores send failures and caps the queue", async () => {
    const h = harness({ failSend: true });
    h.t.track(ev(1)); h.tick();
    await Promise.resolve();
    expect(h.sent.length).toBe(1);   // dropped, no retry storm, no throw
    const capped = createTracker({ send: async () => {}, batch: 100, cap: 3, setTimer: () => 1, clearTimer: () => {} });
    [1, 2, 3, 4, 5].forEach((n) => capped.track(ev(n)));
    expect(capped.pending()).toBe(3);
  });
});

describe("dwellClock", () => {
  it("counts only visible time and resets on take", () => {
    let now = 0;
    const c = dwellClock(() => now);
    now = 10_000; c.pause();          // 10 s visible
    now = 60_000; c.resume();         // hidden for 50 s — not counted
    now = 65_000;
    expect(c.take()).toBe(15);
    now = 68_000;
    expect(c.take()).toBe(3);
  });
});
