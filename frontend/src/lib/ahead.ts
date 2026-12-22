/**
 * Saves load ahead of the tap. The library lives on a computer that may be a slow round trip away, so the saves on
 * screen are fetched while you're still looking at the list, and opening one shows it at once.
 *
 * Gentle by design: only saves that stay on screen for a moment, two at a time, a few KB each, and nothing on a
 * connection that asks to save data. A save fetched ahead but never opened isn't kept for offline reading (query.ts).
 */
import type { QueryClient } from "@tanstack/react-query";

export const AHEAD = { ahead: true } as const; // query meta: fetched ahead, not opened (opening replaces the meta)
const FRESH = 5 * 60_000;
const AT_ONCE = 2;
const LINGER = 250;

type Net = { saveData?: boolean; effectiveType?: string };
export const mayLoadAhead = (net: Net | undefined, online = true): boolean =>
  online && !net?.saveData && !/2g/.test(net?.effectiveType ?? "");

const allowed = () => typeof navigator !== "undefined"
  && mayLoadAhead((navigator as Navigator & { connection?: Net }).connection, navigator.onLine !== false);

export function createAhead(client: Pick<QueryClient, "prefetchQuery">, load: (id: number) => Promise<unknown>, may = allowed) {
  const waiting: number[] = [];
  let running = 0;
  const fetchOne = (id: number) => client.prefetchQuery({ queryKey: ["reel", id], queryFn: () => load(id), staleTime: FRESH, retry: false, meta: AHEAD });
  const next = () => {
    while (running < AT_ONCE && waiting.length) {
      running++;
      fetchOne(waiting.shift()!).finally(() => { running--; next(); });
    }
  };
  return {
    /** On screen: in turn. */
    want(id: number) { if (may() && !waiting.includes(id)) { waiting.push(id); next(); } },
    /** Scrolled away before its turn. */
    forget(id: number) { const i = waiting.indexOf(id); if (i >= 0) waiting.splice(i, 1); },
    /** A finger is on it: now. */
    now(id: number) { this.forget(id); if (may()) void fetchOne(id); },
  };
}

/** Calls `seen` once the element has been on screen for a moment, `gone` when it leaves. Returns the clean-up. */
export function whenSeen(el: Element, seen: () => void, gone: () => void): () => void {
  if (typeof IntersectionObserver === "undefined") return () => {};
  let t: ReturnType<typeof setTimeout> | undefined;
  const io = new IntersectionObserver(([e]) => {
    clearTimeout(t);
    if (e?.isIntersecting) t = setTimeout(seen, LINGER); else gone();
  });
  io.observe(el);
  return () => { clearTimeout(t); io.disconnect(); gone(); };
}
