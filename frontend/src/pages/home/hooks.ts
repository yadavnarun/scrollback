import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { errorText, useApi } from "../../lib/query";
import { fetchToday, resist, type TodayData } from "../../lib/today";
import { buzz } from "../../lib/ux";
import { scopedKey, useScope } from "../../lib/scope";

export const TODAY_KEY = ["today"] as const;

/**
 * GET /api/today, cached by TanStack Query (coming back to Today is instant; it refreshes quietly behind).
 * `refresh` resolves when the new data is in; `setData` edits the cache optimistically.
 * (Replaces a hand-rolled hook whose `alive` ref stayed false after StrictMode's dev remount, leaving the
 * Today card stuck on its skeleton.)
 */
export function useToday() {
  const qc = useQueryClient();
  const scope = useScope(); // Today is per library scope: the key gets { scope } (lib/scope.ts)
  const q = useApi<TodayData>([...TODAY_KEY], fetchToday, { staleTime: 15_000 });
  const setData = useCallback((fn: (d: TodayData) => TodayData) => {
    qc.setQueryData<TodayData>(scopedKey(TODAY_KEY, scope), (d) => (d ? fn(d) : d));
  }, [qc, scope]);
  const { refetch } = q;
  const refresh = useCallback(async () => { await refetch(); }, [refetch]);
  /** stop an in-flight refetch from overwriting an optimistic edit */
  const hold = useCallback(() => qc.cancelQueries({ queryKey: [...TODAY_KEY] }), [qc]);
  return { data: q.data ?? null, error: errorText(q.error), rawError: q.error, loading: q.isPending, refresh, setData, hold };
}

const THRESHOLD = 64;
const HOLD = 52;

/**
 * Custom pull-to-refresh: only starts when the page is scrolled to the very top, pulls with
 * resistance, buzzes once on crossing the threshold, and holds the spinner until `onRefresh` settles.
 */
export function usePullToRefresh(onRefresh: () => Promise<unknown>) {
  const ind = useRef<HTMLDivElement>(null);
  const run = useRef(onRefresh);
  run.current = onRefresh;
  const [refreshing, setRefreshing] = useState(false);
  useEffect(() => {
    let startY = -1, startX = 0, pull = 0, armed = false, busy = false, tracking = false;
    const paint = (px: number, animate: boolean) => {
      const el = ind.current;
      if (!el) return;
      el.style.transition = animate ? "transform 200ms cubic-bezier(0.22, 1, 0.36, 1), opacity 200ms" : "none";
      el.style.transform = `translate(-50%, ${px - 44}px) rotate(${px * 4}deg)`;
      el.style.opacity = String(Math.min(1, px / THRESHOLD));
      el.classList.toggle("armed", px >= THRESHOLD);
    };
    const start = (e: TouchEvent) => {
      if (busy || scrollY > 0 || e.touches.length !== 1 || document.querySelector(".backdrop")) return;
      startY = e.touches[0].clientY; startX = e.touches[0].clientX; pull = 0; armed = false; tracking = false;
    };
    const move = (e: TouchEvent) => {
      if (startY < 0 || busy) return;
      const dy = e.touches[0].clientY - startY, dx = e.touches[0].clientX - startX;
      if (!tracking) {
        if (Math.abs(dx) > Math.abs(dy) || dy <= 4 || scrollY > 0) { if (Math.abs(dx) > 8 || dy < -4) startY = -1; return; }
        tracking = true;
      }
      pull = resist(dy);
      if (!armed && pull >= THRESHOLD) { armed = true; buzz(10); }
      else if (armed && pull < THRESHOLD) armed = false;
      paint(pull, false);
    };
    const end = () => {
      if (startY < 0) return;
      startY = -1;
      if (!tracking) return;
      tracking = false;
      if (pull >= THRESHOLD) {
        busy = true; setRefreshing(true); paint(HOLD, true);
        Promise.resolve(run.current()).finally(() => { busy = false; setRefreshing(false); paint(0, true); });
      } else paint(0, true);
    };
    addEventListener("touchstart", start, { passive: true });
    addEventListener("touchmove", move, { passive: true });
    addEventListener("touchend", end, { passive: true });
    addEventListener("touchcancel", end, { passive: true });
    return () => {
      removeEventListener("touchstart", start);
      removeEventListener("touchmove", move);
      removeEventListener("touchend", end);
      removeEventListener("touchcancel", end);
    };
  }, []);
  return { ind, refreshing };
}

/** Run `fn` when the app comes back to the foreground after being away for more than a few seconds. */
export function useOnVisible(fn: () => void) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    let hiddenAt = 0;
    const on = () => {
      if (document.visibilityState === "hidden") hiddenAt = Date.now();
      else if (hiddenAt && Date.now() - hiddenAt > 4000) { hiddenAt = 0; ref.current(); }
    };
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);
}
