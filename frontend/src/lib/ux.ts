/** Small presentation helpers shared across screens. */

/** Legacy hash palette (kept for old callers/tests). New code: `topicHue(name)` from the kit. */
export const TOPIC_COLORS = ["teal", "indigo", "plum", "rust", "olive", "slate", "rose", "ochre"] as const;
export type TopicColor = (typeof TOPIC_COLORS)[number];

function hashName(name: string): number {
  let h = 0;
  for (const c of name.toLowerCase()) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return h;
}

export function topicColor(name: string): TopicColor {
  return TOPIC_COLORS[hashName(name) % TOPIC_COLORS.length];
}

/* ---------------------------------------------------------------------------------------------
 * Topic hues: allocated, not hashed. Hashing 10 names into 8 buckets collides almost surely, so each topic gets a hue
 * when it first appears (least-used hue, ties broken by the name's hash), and keeps it. Coral is the brand signal and
 * is never a topic hue. The map is remembered on this device so colours never shuffle between visits.
 * ------------------------------------------------------------------------------------------- */

/** Hues a topic can take, in a perceptually spread order. */
export const TOPIC_HUE_SET = ["tangerine", "sky", "lime", "orchid", "mint", "iris", "rose", "cyan", "clay", "slate"] as const;
export type AllocHue = (typeof TOPIC_HUE_SET)[number];

/**
 * Assign hues to `names` (pass them in a stable order, e.g. topic id order). Keeps every assignment in `prev` that is
 * still in use, gives each new name the least-used hue, and repairs collisions when a hue is free again.
 */
export function allocateHues(names: string[], prev: Record<string, AllocHue> = {}, hues: readonly AllocHue[] = TOPIC_HUE_SET,
  weight: Record<string, number> = {}): Record<string, AllocHue> {
  const keys = [...new Set(names.map((n) => n.toLowerCase()))];
  const out: Record<string, AllocHue> = {};
  const used = new Map<AllocHue, number>(hues.map((h) => [h, 0]));
  // Least-used hue, in palette order: the first topics get the most distinct hues and slate (grey) comes last.
  // Once every hue is taken, share with the smallest topics (by `weight`, e.g. save count) so big ones stay unique.
  const load = new Map<AllocHue, number>(hues.map((h) => [h, 0]));
  const pick = (k: string) => {
    const min = Math.min(...used.values());
    if (min === 0) return hues.find((h) => used.get(h) === 0)!;
    let best = hues[hashName(k) % hues.length], bestLoad = Infinity;
    for (const h of hues) if (used.get(h) === min && load.get(h)! < bestLoad) { best = h; bestLoad = load.get(h)!; }
    return best;
  };
  const take = (k: string, h: AllocHue) => { out[k] = h; used.set(h, (used.get(h) ?? 0) + 1); load.set(h, (load.get(h) ?? 0) + (weight[k] ?? 0)); };
  // Keep earlier choices while they don't over-fill a hue (sharing is only allowed once every hue is taken).
  const cap = Math.max(1, Math.ceil(keys.length / hues.length));
  for (const k of keys) {
    const p = prev[k];
    if (p && used.has(p) && used.get(p)! < cap) take(k, p);
  }
  for (const k of keys) if (!out[k]) take(k, pick(k));
  return out;
}

const HUE_STORE = "scrollback.topicHues.v1";
let hueMap: Record<string, AllocHue> = (() => {
  try { return JSON.parse(localStorage.getItem(HUE_STORE) || "{}"); } catch { return {}; }
})();
let hueVersion = 0;
const hueListeners = new Set<() => void>();

/** Feed the user's topics (any order; sorted by id here) so every visible topic gets its own hue. */
export function registerTopics(topics: { id: number; name: string; count?: number }[]) {
  const sorted = [...topics].sort((a, b) => a.id - b.id);
  const weight = Object.fromEntries(sorted.map((t) => [t.name.toLowerCase(), t.count ?? 0]));
  const next = allocateHues(sorted.map((t) => t.name), hueMap, TOPIC_HUE_SET, weight);
  const same = Object.keys(next).length === Object.keys(hueMap).length && Object.entries(next).every(([k, v]) => hueMap[k] === v);
  if (same) return;
  hueMap = next; hueVersion++;
  try { localStorage.setItem(HUE_STORE, JSON.stringify(hueMap)); } catch { /* private mode */ }
  hueListeners.forEach((f) => f());
}

/** A topic's hue: its allocated one, else a hash fallback (until the topic list has loaded once). */
export function allocatedHue(name: string): AllocHue {
  return hueMap[name.toLowerCase()] ?? TOPIC_HUE_SET[hashName(name) % TOPIC_HUE_SET.length];
}
export const topicHueStore = {
  subscribe: (f: () => void) => { hueListeners.add(f); return () => { hueListeners.delete(f); }; },
  version: () => hueVersion,
};

/* ---------------------------------------------------------------------------------------------
 * Navigation
 * ------------------------------------------------------------------------------------------- */

/** True when the previous history entry belongs to this app (React Router numbers its entries: `state.idx`).
 *  `history.length` can't tell — it counts other sites' entries too, so Back from a cold deep link would leave. */
export function canGoBack(): boolean {
  try { return typeof window !== "undefined" && (window.history.state?.idx ?? 0) > 0; } catch { return false; }
}

/* ---------------------------------------------------------------------------------------------
 * On-screen keyboard (phones). `<html data-kb>` is set while a soft keyboard is up; see watchKeyboard() in App.
 * ------------------------------------------------------------------------------------------- */

const EDITABLE = "input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]):not([type=button]):not([type=submit]), textarea, [contenteditable=''], [contenteditable=true]";

/** Starts watching for the soft keyboard; returns a stop function. Heuristic: a coarse pointer, an editable field
 *  focused, and the visual viewport noticeably shorter than the tallest it has been at this width. */
export function watchKeyboard(onChange?: (open: boolean) => void): () => void {
  if (typeof window === "undefined" || typeof matchMedia !== "function") return () => {};
  const vv = window.visualViewport;
  const coarse = matchMedia("(pointer: coarse)");
  let width = innerWidth;
  let tallest = vv?.height ?? innerHeight;
  let open = false;
  const set = (v: boolean) => {
    if (v === open) return;
    open = v;
    if (v) document.documentElement.setAttribute("data-kb", ""); else document.documentElement.removeAttribute("data-kb");
    onChange?.(v);
  };
  const check = () => {
    const h = vv?.height ?? innerHeight;
    if (innerWidth !== width) { width = innerWidth; tallest = h; }
    const editing = !!document.activeElement?.matches?.(EDITABLE);
    if (!editing) tallest = Math.max(tallest, h);
    // `interactive-widget=resizes-content` shrinks the layout viewport too, so compare against the tallest seen.
    const shrunk = h < tallest - 120;
    // Phones without visualViewport support: assume a focused field on a small touch screen means a keyboard.
    const fallback = !vv && coarse.matches && innerWidth < 768;
    set(coarse.matches && editing && (shrunk || fallback));
  };
  const later = () => setTimeout(check, 250); // the keyboard animates in after focus
  vv?.addEventListener("resize", check);
  addEventListener("resize", check);
  document.addEventListener("focusin", later);
  document.addEventListener("focusout", later);
  check();
  return () => {
    vv?.removeEventListener("resize", check);
    removeEventListener("resize", check);
    document.removeEventListener("focusin", later);
    document.removeEventListener("focusout", later);
    set(false);
  };
}

export function groupByDay<T extends { created_at: string | null }>(items: T[], now = new Date()): { label: string; items: T[] }[] {
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const today = day(now);
  const groups: { label: string; items: T[] }[] = [];
  for (const it of items) {
    const d = it.created_at ? new Date(it.created_at) : now;
    const diff = Math.round((today - day(d)) / 86400000);
    const label = diff <= 0 ? "Today" : diff === 1 ? "Yesterday"
      : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) }).replace(",", "");
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.items.push(it);
    else groups.push({ label, items: [it] });
  }
  return groups;
}

/** README section on exporting Instagram cookies (Settings › Instagram "How?"). */
export const COOKIES_HELP = "https://github.com/yadavnarun/scrollback#instagram-downloads-cookies";

export type ErrorAction = { label: string; to?: string; action?: "retry" | "delete" };

const ACTIONS: Record<string, ErrorAction> = {
  ig_login: { label: "Instagram cookies", to: "/settings#instagram" },
  unreadable: { label: "Delete", action: "delete" },
  reddit_key: { label: "Add Reddit key", to: "/settings#reddit" },
  gone: { label: "Delete", action: "delete" },
  blocked: { label: "Retry", action: "retry" },
  ai_setup: { label: "Fix AI settings", to: "/settings#ai" },
  ai: { label: "Retry", action: "retry" },
  fetch: { label: "Retry", action: "retry" },
  processing: { label: "Retry", action: "retry" },
};

export function errorAction(code: string | null | undefined): ErrorAction | null {
  return code ? ACTIONS[code] ?? { label: "Retry", action: "retry" } : null;
}

export const ERROR_TITLE: Record<string, string> = {
  ig_login: "Instagram wants a login",
  rate_limited: "Site was busy — retrying automatically",
  reddit_key: "Reddit needs a key",
  gone: "Post is private or deleted",
  blocked: "The site refused the download",
  ai_setup: "AI isn't set up",
  ai: "The AI couldn't finish",
  fetch: "Couldn't fetch it",
  processing: "Processing failed",
  unreadable: "Couldn't read this file",
};

/** Merge a freshly fetched first page into a longer list: update in place, new items on top, keep the rest. */
export function mergeFirstPage<T extends { id: number }>(existing: T[], fresh: T[]): T[] {
  const byId = new Map(fresh.map((x) => [x.id, x]));
  const known = new Set(existing.map((x) => x.id));
  return [...fresh.filter((x) => !known.has(x.id)), ...existing.map((x) => byId.get(x.id) ?? x)];
}

export function fmtTime(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(r)}` : `${m}:${pad(r)}`;
}

/** A tiny haptic tick (Android); silently does nothing elsewhere. */
export function buzz(pattern: number | number[] = 8) {
  try {
    // Chrome logs an intervention unless the page has had a user gesture; skip quietly instead.
    const ua = (navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation;
    if (ua && !ua.hasBeenActive) return;
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) navigator.vibrate?.(pattern);
  } catch { /* unsupported */ }
}

export const smooth = (): ScrollBehavior =>
  typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
