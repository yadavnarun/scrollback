/** Browse-area API calls, and the "Claude is writing it" state shared by topic and creator pages. */
import { req } from "./api";

export type TagCount = { tag: string; count: number };
export const browseApi = {
  tags: () => req<TagCount[]>("/api/tags"),
  techniques: () => req<{ technique: string; count: number }[]>("/api/techniques"),
};

/*
 * A write-up (topic synthesis, creator analysis) runs in the background and lands a minute later. While it runs the
 * button stays busy — also after leaving and coming back — so a second tap can't start a second run. The run is
 * done when the write-up's timestamp moves on; after RUN_TTL we stop waiting (it failed or the worker is off).
 */
export const RUN_TTL = 5 * 60_000;
type Run = { at: number; since: string | null };
type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const KEY = (k: string) => `scrollback.run.${k}`;

function store(): Store | null {
  try { return typeof sessionStorage !== "undefined" ? sessionStorage : null; } catch { return null; }
}

/** Remember that a run started while the write-up was stamped `since` (null = never written). */
export function startRun(key: string, since: string | null, now = Date.now(), s: Store | null = store()) {
  try { s?.setItem(KEY(key), JSON.stringify({ at: now, since } satisfies Run)); } catch { /* private mode: busy for this render only */ }
}

/** Is a run still on its way? Clears itself once the stamp changed or the run is too old — so only call it with
 *  loaded data (a missing stamp while loading would look like "changed"). */
export function runPending(key: string, current: string | null, now = Date.now(), s: Store | null = store()): boolean {
  let run: Run | null = null;
  try { run = JSON.parse(s?.getItem(KEY(key)) ?? "null"); } catch { run = null; }
  if (!run) return false;
  if (current !== run.since || now - run.at > RUN_TTL) {
    try { s?.removeItem(KEY(key)); } catch { /* */ }
    return false;
  }
  return true;
}

/** Forget a run (it failed to start). */
export function clearRun(key: string, s: Store | null = store()) {
  try { s?.removeItem(KEY(key)); } catch { /* */ }
}
