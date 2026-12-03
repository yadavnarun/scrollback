/** Pure helpers for the item (detail) page and the list/topic/tag page. */
import type { InsightT, ReelCard, ReelDetail } from "./api";

/** The detail response also carries the creator's id (so @handle can link to the creator page). */
export type ItemDetail = ReelDetail & { creator_id?: number | null };

export const DEVA = /[ऀ-ॿ]/;
/** lang="hi" for Devanagari text so the right font and line-height kick in. */
export const langOf = (s: string | null | undefined): "hi" | undefined => (s && DEVA.test(s) ? "hi" : undefined);

export type PointFilter = "all" | "core" | "tactic";

export function matchesFilter(i: Pick<InsightT, "importance" | "kind">, f: PointFilter): boolean {
  return f === "all" || (f === "core" ? i.importance === "core" : i.kind === "tactic");
}

/** Filter chips worth showing: only ones that would actually narrow the list (and leave something). */
export function pointFilters(points: Pick<InsightT, "importance" | "kind">[]): PointFilter[] {
  const useful = (["core", "tactic"] as const).filter((f) => {
    const n = points.filter((p) => matchesFilter(p, f)).length;
    return n > 0 && n < points.length;
  });
  return useful.length ? ["all", ...useful] : [];
}

/** Small overline above a key point: "Key", "Key · Principle", "Tactic"… or nothing for plain facts. */
export function pointOverline(i: Pick<InsightT, "importance" | "kind">): string | null {
  const parts = [i.importance === "core" ? "Key" : null, i.kind === "principle" ? "Principle" : i.kind === "tactic" ? "Tactic" : null];
  const s = parts.filter(Boolean).join(" · ");
  return s || null;
}

export function updatePoint(points: InsightT[], id: number, patch: Partial<InsightT>): InsightT[] {
  return points.map((p) => (p.id === id ? { ...p, ...patch } : p));
}

const LANG: Record<string, string> = { hi: "Hindi", en: "English", ur: "Urdu", ta: "Tamil", te: "Telugu", mr: "Marathi", bn: "Bengali" };

export type SourceTab = { k: "body" | "tr" | "en" | "scr" | "cap"; label: string; text: string };

type SourceFields = Pick<ReelDetail, "kind" | "body_text" | "transcript_original" | "transcript_lang" | "transcript_en" | "screen_text" | "caption">;

export function sourceTabs(r: SourceFields): SourceTab[] {
  const tabs: (SourceTab | null)[] = [
    r.body_text ? { k: "body", label: r.kind === "web" ? "Article" : r.kind === "hn" || r.kind === "reddit" ? "Post & comments" : "Text", text: r.body_text } : null,
    r.transcript_original ? { k: "tr", label: `Transcript${r.transcript_lang && r.transcript_lang !== "en" ? ` · ${LANG[r.transcript_lang] || r.transcript_lang}` : ""}`, text: r.transcript_original } : null,
    r.transcript_en && r.transcript_lang !== "en" ? { k: "en", label: "English", text: r.transcript_en } : null,
    r.screen_text ? { k: "scr", label: "On screen", text: r.screen_text } : null,
    r.caption ? { k: "cap", label: "Caption", text: r.caption } : null,
  ];
  return tabs.filter((t): t is SourceTab => t !== null);
}

/** features.entities as a clean string list (it's untyped JSON from the backend). */
export function entitiesOf(features: Record<string, unknown> | null | undefined): string[] {
  const e = features?.entities;
  if (!Array.isArray(e)) return [];
  const seen = new Set<string>();
  return e.filter((x): x is string => typeof x === "string" && !!x.trim()).map((x) => x.trim())
    .filter((x) => (seen.has(x.toLowerCase()) ? false : (seen.add(x.toLowerCase()), true)));
}

/** "1:05" style duration, or null for missing/zero. */
export function fmtDuration(s: number | null | undefined): string | null {
  if (!s || s < 1) return null;
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), r = t % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(r)}` : `${m}:${pad(r)}`;
}

/** The card handed over by the list (router state), if it's for this item. */
export function seedCard(state: unknown, id: number): ReelCard | null {
  const c = (state as { card?: ReelCard } | null)?.card;
  return c && typeof c === "object" && c.id === id ? c : null;
}

/** Topics most common across a set of items — gives a tag page a sense of where it lives. */
export function topTopics(items: Pick<ReelCard, "topics">[], n = 3): { id: number; name: string; count: number }[] {
  const m = new Map<number, { id: number; name: string; count: number }>();
  for (const it of items) for (const t of it.topics) {
    const cur = m.get(t.id) ?? { id: t.id, name: t.name, count: 0 };
    cur.count++; m.set(t.id, cur);
  }
  return [...m.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)).slice(0, n);
}

/** "1 save" / "3 saves" — the one noun for the things people keep (DESIGN §10). */
export const savedCount = (n: number | null | undefined) => (n == null ? "" : `${n} ${n === 1 ? "save" : "saves"}`);

/** Host of a URL without "www." ("" when missing or unparseable). */
export function hostOf(u: string | null | undefined): string {
  try { return u ? new URL(u).hostname.replace(/^www\./, "") : ""; } catch { return ""; }
}

/** Title for a save that has none yet: a failed one says where it came from (the failure panel says what went wrong). */
export function placeholderTitle(r: Pick<ReelCard, "status" | "url" | "kind">, kindName: string): string {
  if (r.status === "failed") return `Saved from ${hostOf(r.url) || kindName}`;
  return "Understanding this save…";
}

/** What went wrong, in one plain line per error code (the raw pipeline text goes behind "Details"). */
const FAILED_BODY: Record<string, string> = {
  ig_login: "Instagram asked for a login before it would share this. Fresh cookies from your browser fix it.",
  reddit_key: "Scrollback needs a free Reddit key to read posts. Adding one takes about two minutes.",
  gone: "The post is private or was deleted, so there's nothing left to read.",
  blocked: "The site wouldn't let Scrollback download it. A retry sometimes works; a screenshot always does.",
  rate_limited: "The site asked Scrollback to slow down. It will try again by itself.",
  ai: "The AI step stopped before it finished. A retry usually works.",
  fetch: "Scrollback couldn't download it. Check the link still opens, then retry.",
  processing: "Something broke while understanding it. A retry usually works.",
};
export function failedBody(code: string | null | undefined): string {
  return FAILED_BODY[code || ""] ?? FAILED_BODY.processing;
}

/** The raw pipeline error, minus the stage prefix ("fetch failed: …"), for the Details disclosure. */
export function rawError(e: string | null | undefined): string | null {
  const s = (e || "").replace(/^\s*[a-z_ ]+ failed:\s*/i, "").trim();
  return s || null;
}
