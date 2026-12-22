/** Search helpers: which words to highlight, a snippet window around the match, recent searches, topic facets. */
import type { ReelCard, TopicRef } from "./api";

const STOP = new Set(("a an and are as at be by did do does for from has have how i in is it me my of on or so that the this to was what " +
  "when where which who why with you your about ki ka ke ko hai mein se aur kya kaise").split(" "));
const WORD = /[\p{L}\p{M}\p{N}]+/gu;

/** Words worth highlighting from the typed query and the interpreted (e.g. Hinglish → English) query. */
export function queryTerms(q: string, interpreted?: string | null): string[] {
  const out = new Set<string>();
  for (const src of [q, interpreted ?? ""]) {
    for (const m of src.toLowerCase().matchAll(WORD)) {
      const w = m[0];
      const deva = /[ऀ-ॿ]/.test(w);
      if ((deva || w.length >= 2) && !STOP.has(w)) out.add(w);
    }
  }
  return [...out].sort((a, b) => b.length - a.length);
}

type Results = { term: string; items: unknown[] };
/** Which results to show for `term`: the full search's once they're in; until then the saves containing the words, if
 *  there are any; else whatever was on screen (greyed out by the page). `partial`: the full search is still to come. */
export function pickResults<T extends Results>(term: string, full: { data?: T; stale: boolean }, words: { data?: T; stale: boolean }):
  { data: T | undefined; partial: boolean } {
  if (!term) return { data: undefined, partial: false };
  if (full.data?.term === term && !full.stale) return { data: full.data, partial: false };
  if (words.data?.term === term && !words.stale && words.data.items.length) return { data: words.data, partial: true };
  return { data: full.data ?? words.data, partial: false };
}

export type Seg = { text: string; hit: boolean };
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Split text into highlighted / plain runs. Terms match at the start of a word (so "price" hits "pricing"). */
export function highlight(text: string, terms: string[]): Seg[] {
  if (!text) return [];
  if (!terms.length) return [{ text, hit: false }];
  const re = new RegExp(`(?<![\\p{L}\\p{M}\\p{N}])(?:${terms.map(esc).join("|")})[\\p{L}\\p{M}\\p{N}]*`, "giu");
  const out: Seg[] = [];
  let last = 0;
  for (const m of text.matchAll(re)) {
    const i = m.index ?? 0;
    if (i > last) out.push({ text: text.slice(last, i), hit: false });
    out.push({ text: m[0], hit: true });
    last = i + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last), hit: false });
  return out;
}

/** Trim a long snippet so the first match sits near the start (it is clamped to two lines in the list). */
export function snippetWindow(text: string, terms: string[], lead = 48): string {
  // the server marks cut ends with "..." — set them as a real ellipsis
  const clean = text.replace(/\s+/g, " ").trim().replace(/^(?:\.{3}|…)\s*/, "…").replace(/\s*(?:\.{3}|…)$/, "…");
  const segs = highlight(clean, terms);
  let pos = 0;
  for (const s of segs) { if (s.hit) break; pos += s.text.length; }
  if (pos >= clean.length || pos <= lead) return clean;
  const body = clean.startsWith("…") ? clean.slice(1) : clean; // re-cutting replaces a leading ellipsis
  pos -= clean.length - body.length;
  let start = body.lastIndexOf(" ", pos - lead);
  start = start < 0 ? pos - lead : start + 1;
  return "…" + body.slice(start);
}

/** Topics that appear in a result set, most frequent first. */
export function topicFacets(items: Pick<ReelCard, "topics">[], max = 8): (TopicRef & { n: number })[] {
  const by = new Map<number, TopicRef & { n: number }>();
  for (const it of items) for (const t of it.topics ?? []) {
    const f = by.get(t.id);
    if (f) f.n++; else by.set(t.id, { ...t, n: 1 });
  }
  return [...by.values()].sort((a, b) => b.n - a.n || a.name.localeCompare(b.name)).slice(0, max);
}

/* ---------- recent searches (per device, best effort) ---------- */

export const RECENT_KEY = "rm.recentSearches";
type Store = Pick<Storage, "getItem" | "setItem">;
const ls = (): Store | null => { try { return localStorage; } catch { return null; } };

export function loadRecent(store: Store | null = ls()): string[] {
  try { const v = JSON.parse(store?.getItem(RECENT_KEY) || "[]"); return Array.isArray(v) ? v.filter((x) => typeof x === "string") : []; }
  catch { return []; }
}
export function pushRecent(q: string, store: Store | null = ls(), max = 8): string[] {
  const next = [q, ...loadRecent(store).filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, max);
  try { store?.setItem(RECENT_KEY, JSON.stringify(next)); } catch { /* private mode */ }
  return next;
}
export function removeRecent(q: string, store: Store | null = ls()): string[] {
  const next = loadRecent(store).filter((x) => x !== q);
  try { store?.setItem(RECENT_KEY, JSON.stringify(next)); } catch { /* private mode */ }
  return next;
}
