/** Recall: the data shape, spaced-interval preview, swipe-to-grade maths and the undoable grade queue. */
import { req, type RecallCard } from "./api";

export type Grade = "forgot" | "fuzzy" | "good";
export const GRADES: Grade[] = ["forgot", "fuzzy", "good"];
export const GRADE_LABEL: Record<Grade, string> = { forgot: "Forgot", fuzzy: "Fuzzy", good: "Got it" };

export type DueCard = RecallCard & {
  interval_days?: number; ease?: number; next_intervals?: Record<Grade, number>; at_s?: number | null; insight_kind?: string; has_video?: boolean; url?: string | null;
};
/** Days in a row with a Recall answer; alive until a whole day is missed (`today`: done today already). */
export type Streak = { days: number; today: boolean };
export type RecallToday = { cards: DueCard[]; reviewed_today?: number; daily_limit?: number; next_due_at?: string | null; streak?: Streak };

/** The streak once this session's answers count: today joins it if you answered anything. */
export function streakAfter(s: Streak | undefined, answeredNow: number): number {
  if (!s) return answeredNow ? 1 : 0;
  return s.today || !answeredNow ? s.days : s.days + 1;
}

/** Words for a streak of `days` (counting today). */
export function streakLabel(days: number): string | null {
  return days >= 2 ? `${days}-day streak` : days === 1 ? "Day 1 of a streak" : null;
}

export const recallApi = {
  today: (limit = 5) => req<RecallToday>(`/api/review/today?limit=${limit}`),
  /** `at`: when it was answered; the server treats a re-sent grade the card has moved past as a duplicate. */
  grade: (cardId: number, grade: Grade, at?: string) =>
    req<{ id: number; due_at: string; interval_days: number }>(`/api/review/${cardId}`, {
      method: "POST", body: JSON.stringify(at ? { grade, at } : { grade }), keepalive: true,
    }),
};

/* ---------- grades not yet confirmed: kept on the device until the server has them ---------- */

export type PendingGrade = { id: number; grade: Grade; at: string };
const PENDING_BASE = "scrollback.recall-pending";
// Kept per signed-in user, so on a shared browser one person's unsent answers never go out under someone else's
// sign-in (where they'd 404 and be dropped). Set by the app once it knows who's signed in (pendingGrades.forUser).
let pendingKey = PENDING_BASE;

function readPending(): PendingGrade[] {
  try { return JSON.parse(localStorage.getItem(pendingKey) || "[]"); } catch { return []; }
}
function writePending(list: PendingGrade[]) {
  try { list.length ? localStorage.setItem(pendingKey, JSON.stringify(list)) : localStorage.removeItem(pendingKey); }
  catch { /* private mode / full: the unload flush is all we have */ }
}

/** A leaving page can't be trusted to finish sending (iOS especially), so every answer is written down here first. */
export const pendingGrades = {
  /** Use `userId`'s list from now on. */
  forUser(userId: number) {
    pendingKey = `${PENDING_BASE}.${userId}`;
    try {  // 0.5-0.6 kept one list for everyone: it becomes the first signed-in user's
      const old = localStorage.getItem(PENDING_BASE);
      if (old && !localStorage.getItem(pendingKey)) localStorage.setItem(pendingKey, old);
      localStorage.removeItem(PENDING_BASE);
    } catch { /* storage unavailable */ }
  },
  list: readPending,
  add(p: PendingGrade) { writePending([...readPending().filter((x) => !(x.id === p.id && x.at === p.at)), p]); },
  remove(p: Pick<PendingGrade, "id" | "at">) { writePending(readPending().filter((x) => !(x.id === p.id && x.at === p.at))); },
};

/** Send answers a previous visit didn't confirm (the server ignores any it already has). Returns how many landed. */
/** Send the grades a closed page didn't confirm. Returns how many the server applied (re-sends it had already
 *  applied come back as duplicates and don't count). */
export async function replayPendingGrades(send: (id: number, g: Grade, at: string) => Promise<unknown> = recallApi.grade): Promise<number> {
  let sent = 0;
  for (const p of readPending()) {
    try {
      const res = await send(p.id, p.grade, p.at);
      pendingGrades.remove(p);
      if (!(res as { duplicate?: boolean } | undefined)?.duplicate) sent++;
    }
    catch (e) { if ((e as { status?: number })?.status === 404) pendingGrades.remove(p); /* else: next time */ }
  }
  return sent;
}

/* ---------- intervals ---------- */

/** Days until the card comes back for each grade — FSRS preview from the server (`next_intervals`), with the
 *  old SM-2 estimate as a fallback for responses that don't carry it. Prefer this over `nextInterval`. */
export function nextIntervalFor(grade: Grade, card: DueCard): number {
  return card.next_intervals?.[grade] ?? nextInterval(grade, card.interval_days, card.ease);
}

/* legacy SM-2 estimate (kept as a fallback only; the backend now schedules with FSRS) */

const round1 = (n: number) => Math.round(n * 10) / 10;
const goodInterval = (i: number, ease: number) => (i < 1 ? 1 : i < 3 ? 3 : round1(i * ease));

/** Days until the card comes back for each grade. */
export function nextInterval(grade: Grade, interval = 0, ease = 2.5): number {
  if (grade === "forgot") return 1;
  if (grade === "fuzzy") return Math.min(goodInterval(interval, ease), Math.max(1, round1(interval * 1.2)));
  return goodInterval(interval, ease);
}

/** "1d", "4d", "3w", "2mo", "1y". */
export function fmtInterval(days: number): string {
  if (days < 13.5) return `${Math.max(1, Math.round(days))}d`;
  if (days < 60) return `${Math.round(days / 7)}w`;
  if (days < 365) return `${Math.round(days / 30)}mo`;
  return `${Math.round(days / 365)}y`;
}

/** Plain-English version for toasts and the finish screen. */
export function inWords(days: number): string {
  const d = Math.max(1, Math.round(days));
  if (d === 1) return "tomorrow";
  if (d < 14) return `in ${d} days`;
  if (d < 60) return `in ${Math.round(d / 7)} weeks`;
  if (d < 365) return `in ${Math.round(d / 30)} months`;
  return "in a year or so";
}

/* ---------- swipe ---------- */

export const SWIPE_DIST = 96;      // px of travel that commits a grade
export const FLICK_SPEED = 0.5;    // px/ms — a fast flick commits early…
export const FLICK_MIN = 32;       // …once it has moved at least this far

/** Which grade a drag is heading towards (right = good, left = forgot, up = fuzzy) and how sure (0..1). */
export function dragIntent(dx: number, dy: number): { grade: Grade | null; strength: number } {
  const ax = Math.abs(dx), ay = Math.abs(dy);
  if (ax < 8 && ay < 8) return { grade: null, strength: 0 };
  if (ay > ax) return dy < 0 ? { grade: "fuzzy", strength: Math.min(1, -dy / SWIPE_DIST) } : { grade: null, strength: 0 };
  return { grade: dx > 0 ? "good" : "forgot", strength: Math.min(1, ax / SWIPE_DIST) };
}

/** The grade a released drag commits to, or null to spring back. v = release velocity in px/ms. */
export function swipeGrade(dx: number, dy: number, vx = 0, vy = 0): Grade | null {
  const ax = Math.abs(dx), ay = Math.abs(dy);
  if (ay > ax) {
    if (dy >= 0) return null;
    return -dy >= SWIPE_DIST || (-vy >= FLICK_SPEED && -dy >= FLICK_MIN) ? "fuzzy" : null;
  }
  if (dx >= SWIPE_DIST || (vx >= FLICK_SPEED && dx >= FLICK_MIN)) return "good";
  if (-dx >= SWIPE_DIST || (-vx >= FLICK_SPEED && -dx >= FLICK_MIN)) return "forgot";
  return null;
}

/** Velocity over the last ~80ms of pointer samples. */
export function releaseVelocity(samples: { x: number; y: number; t: number }[]): { vx: number; vy: number } {
  if (samples.length < 2) return { vx: 0, vy: 0 };
  const last = samples[samples.length - 1];
  let first = samples[0];
  for (let i = samples.length - 2; i >= 0; i--) { first = samples[i]; if (last.t - samples[i].t >= 80) break; }
  const dt = Math.max(1, last.t - first.t);
  return { vx: (last.x - first.x) / dt, vy: (last.y - first.y) / dt };
}

/* ---------- undoable grades ---------- */

type Timers = { set: (fn: () => void, ms: number) => unknown; clear: (h: unknown) => void };
const realTimers: Timers = { set: (fn, ms) => setTimeout(fn, ms), clear: (h) => clearTimeout(h as number) };

/**
 * Holds the latest grade for `delay` ms so it can be undone without the backend knowing.
 * A new grade (or flush) sends the held one first; undo() hands it back unsent.
 */
export class GradeQueue<T> {
  private held: { item: T; grade: Grade; at: string; timer: unknown } | null = null;
  constructor(
    private send: (item: T, grade: Grade, at: string) => Promise<unknown>,
    private onFail: (item: T, grade: Grade, err: unknown) => void,
    private delay = 4000,
    private timers: Timers = realTimers,
    /** told about each answer as it's made / undone / confirmed (see pendingGrades) */
    private journal?: { add(item: T, grade: Grade, at: string): void; remove(item: T, at: string): void },
  ) {}

  push(item: T, grade: Grade) {
    this.flush();
    const at = new Date().toISOString();
    this.journal?.add(item, grade, at);
    this.held = { item, grade, at, timer: this.timers.set(() => this.flush(), this.delay) };
  }

  undo(): { item: T; grade: Grade } | null {
    const h = this.held;
    if (!h) return null;
    this.timers.clear(h.timer);
    this.held = null;
    this.journal?.remove(h.item, h.at);
    return { item: h.item, grade: h.grade };
  }

  flush() {
    const h = this.held;
    if (!h) return;
    this.timers.clear(h.timer);
    this.held = null;
    this.send(h.item, h.grade, h.at).then(() => this.journal?.remove(h.item, h.at), (e) => this.onFail(h.item, h.grade, e));
  }

  get pending() { return this.held ? { item: this.held.item, grade: this.held.grade } : null; }
}

/* ---------- text ---------- */

/** Keep hyphenated compounds on one line ("3‑second hook", "on‑screen"): a non-breaking hyphen (U+2011) between
 *  word characters. For short card text only — long reading text should keep its normal break opportunities. */
export function keepCompounds(s: string): string {
  return s.replace(/(?<=[\p{L}\p{N}])-(?=[\p{L}\p{N}])/gu, "‑");
}
