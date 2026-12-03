/** Self-learning: a tiny batched tracker for signals the owner already gives (opening, reading, clicking, asking).
 *  Never blocks the UI: track() only queues; batches go out every few seconds and, when the page is hidden or
 *  closed, via navigator.sendBeacon. Failures are ignored — a lost signal costs nothing. */
import { useEffect } from "react";
import { req } from "./api";

export type TrackKind = "item_open" | "item_dwell" | "source_open" | "search_click" | "ask";
export type TrackEvent = { kind: TrackKind; reel_id?: number | null; insight_id?: number | null; data?: Record<string, unknown> };

type Opts = {
  send: (events: TrackEvent[]) => Promise<unknown>;
  beacon?: (events: TrackEvent[]) => boolean;
  delayMs?: number;   // wait this long to batch events together
  batch?: number;     // flush right away once this many are queued (also the max per request)
  cap?: number;       // queue limit; the oldest are dropped beyond it
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (t: unknown) => void;
};

export function createTracker({ send, beacon, delayMs = 5000, batch = 20, cap = 200,
  setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (t) => clearTimeout(t as number) }: Opts) {
  let queue: TrackEvent[] = [];
  let timer: unknown = null;
  const beforeHide = new Set<() => void>();

  const take = (n: number) => { const out = queue.slice(0, n); queue = queue.slice(n); return out; };
  const cancel = () => { if (timer !== null) { clearTimer(timer); timer = null; } };

  function flush() {
    cancel();
    while (queue.length) {
      const events = take(batch);
      try { send(events).catch(() => { /* ignored */ }); } catch { /* ignored */ }
    }
  }

  /** Page going away: let open measurements (dwell) record, then hand everything to the browser. */
  function flushOnHide() {
    beforeHide.forEach((fn) => { try { fn(); } catch { /* ignored */ } });
    cancel();
    while (queue.length) {
      const events = take(batch);
      let ok = false;
      try { ok = !!beacon?.(events); } catch { ok = false; }
      if (!ok) { try { send(events).catch(() => { /* ignored */ }); } catch { /* ignored */ } }
    }
  }

  function track(e: TrackEvent) {
    queue.push(e);
    if (queue.length > cap) queue = queue.slice(queue.length - cap);
    if (queue.length >= batch) flush();
    else if (timer === null) timer = setTimer(() => { timer = null; flush(); }, delayMs);
  }

  return {
    track, flush, flushOnHide,
    onHide: (fn: () => void) => { beforeHide.add(fn); return () => { beforeHide.delete(fn); }; },
    pending: () => queue.length,
  };
}

const body = (events: TrackEvent[]) => JSON.stringify({ events });

const tracker = createTracker({
  send: (events) => req("/api/events", { method: "POST", body: body(events), keepalive: true }),
  beacon: (events) => typeof navigator !== "undefined" && typeof navigator.sendBeacon === "function"
    && navigator.sendBeacon("/api/events", new Blob([body(events)], { type: "application/json" })),
});

if (typeof window !== "undefined" && typeof document !== "undefined") {
  addEventListener("pagehide", tracker.flushOnHide);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") tracker.flushOnHide(); });
}

/** Record a signal. Fire-and-forget. */
export function track(e: TrackEvent) {
  try { tracker.track(e); } catch { /* never let tracking break the page */ }
}

/** Visible seconds between two clock readings, as tracked by `dwellClock`. */
export function dwellClock(now: () => number = () => Date.now()) {
  let start: number | null = now();
  let acc = 0;
  return {
    pause() { if (start !== null) { acc += now() - start; start = null; } },
    resume() { if (start === null) start = now(); },
    /** Seconds so far, and reset (the clock keeps running if it was). */
    take() {
      const running = start !== null;
      if (running) { acc += now() - start!; start = now(); }
      const s = Math.round(acc / 1000); acc = 0; return s;
    },
  };
}

/** Item page: "opened" on arrival, and how long it was actually on screen when the owner leaves (or hides the app). */
export function useItemTracking(reelId: number) {
  useEffect(() => {
    if (!reelId) return;
    track({ kind: "item_open", reel_id: reelId });
    const clock = dwellClock();
    const report = () => { const s = clock.take(); if (s >= 2) track({ kind: "item_dwell", reel_id: reelId, data: { seconds: Math.min(s, 3600) } }); };
    const vis = () => { if (document.visibilityState === "visible") clock.resume(); else clock.pause(); };
    const offHide = tracker.onHide(() => { clock.pause(); report(); });
    document.addEventListener("visibilitychange", vis);
    return () => { document.removeEventListener("visibilitychange", vis); offHide(); clock.pause(); report(); };
  }, [reelId]);
}
