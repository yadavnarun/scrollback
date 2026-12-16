/** Data and pure helpers for the Today (home) screen. */
import { req, type PracticeT, type ReelCard } from "./api";

export type CardWithInsight = ReelCard & { core_insight: string | null };
export type PastCard = CardWithInsight & { on_this_day: boolean; unopened?: boolean };
export type TodayData = {
  recall: { due: number; next_due_at: string | null; total: number; streak?: { days: number; today: boolean } };
  just_understood: CardWithInsight[];
  connection: { a: ReelCard; b: ReelCard; reason: string; created_at: string | null } | null;
  past: PastCard[];
  practice: PracticeT[];
  digest: { id: number; week_start: string; item_count: number; created_at: string } | null;
  failed: number;
};

export const fetchToday = () => req<TodayData>("/api/today");

const DAY = 86400000;
const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** "TUE · 2 DEC" */
export function dateOverline(d = new Date()): string {
  const wd = d.toLocaleDateString("en-GB", { weekday: "short" });
  const dm = d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  return `${wd} · ${dm}`.toUpperCase();
}

/** Rubber-band pull distance: 1:1-ish at first, then flattening out towards `max`. */
export function resist(dy: number, max = 140): number {
  if (dy <= 0) return 0;
  return max * (1 - Math.exp(-dy / max)); // threshold 64 is reached after ~85px of finger travel
}

/** When the next recall cards come due, in a few calm words. */
export function nextDueLabel(iso: string | null, now = new Date()): string {
  if (!iso) return "Star a key point on any save to add it";
  const days = Math.round((startOfDay(new Date(iso)) - startOfDay(now)) / DAY);
  if (days <= 0) return "More later today";
  if (days === 1) return "Next cards tomorrow";
  if (days < 7) return `Next cards on ${new Date(iso).toLocaleDateString("en-GB", { weekday: "long" })}`;
  return `Next cards in ${days} days`;
}

/** "A year ago today", "3 months ago today", "5 weeks ago". */
export function pastLabel(createdAt: string | null, onThisDay: boolean, now = new Date()): string {
  if (!createdAt) return "From a while back";
  const c = new Date(createdAt);
  const months = (now.getFullYear() - c.getFullYear()) * 12 + now.getMonth() - c.getMonth();
  if (onThisDay && months >= 1) {
    if (months % 12 === 0) return months === 12 ? "A year ago today" : `${months / 12} years ago today`;
    return months === 1 ? "A month ago today" : `${months} months ago today`;
  }
  const days = Math.round((startOfDay(now) - startOfDay(c)) / DAY);
  if (days < 7) return days <= 1 ? "Yesterday" : `${days} days ago`;
  if (days < 60) { const w = Math.round(days / 7); return w === 1 ? "A week ago" : `${w} weeks ago`; }
  if (months < 24) return `${months} months ago`;
  return `${Math.floor(months / 12)} years ago`;
}

/** What the Today card shows for "Try this week": the next open tactic, how many more, how many used. */
export function practiceSummary(list: PracticeT[]) {
  const open = list.filter((p) => p.status === "planned");
  return { current: open[0] ?? null, more: Math.max(0, open.length - 1), used: list.filter((p) => p.status === "done").length };
}

/** Whether the latest digest is worth a row on Today: written in the last 8 days and not opened yet. */
export function digestIsFresh(d: TodayData["digest"], seenId: string | null, now = Date.now()): boolean {
  return !!d && String(d.id) !== seenId && now - new Date(d.created_at).getTime() < 8 * DAY;
}

export const isHindi = (s: string | null | undefined) => !!s && /[ऀ-ॿ]/.test(s);

/** The one-sentence "edition" line under the Today masthead: what's waiting, in plain words. */
export function editionDek(d: Pick<TodayData, "recall" | "just_understood" | "connection" | "past">): string {
  const parts: string[] = [];
  const due = d.recall.due, fresh = d.just_understood.length;
  if (due) parts.push(`${due} card${due === 1 ? "" : "s"} to recall`);
  if (fresh) parts.push(`${fresh} new thing${fresh === 1 ? "" : "s"} understood`);
  if (d.connection) parts.push("a connection you didn't see coming");
  if (!parts.length) return d.past.length ? "A quiet one. Here's something from your past." : "A quiet one. Everything's filed.";
  const s = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
  return `${s[0].toUpperCase()}${s.slice(1)}.`;
}
