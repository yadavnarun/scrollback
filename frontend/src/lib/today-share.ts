/** Pure helpers for the Share confirmation screen's live progress and mini result. */
import type { InsightT } from "./api";

const STEPS = ["fetch", "media", "transcribe", "visual", "understand", "verify", "craft", "index"] as const;
const LABEL: Record<string, string> = {
  fetch: "Fetching", media: "Preparing", visual: "Reading the screen", transcribe: "Transcribing",
  craft: "Studying the edit", understand: "Understanding", verify: "Double-checking", index: "Filing it away",
};

/** A calm label and a 0..1 progress fraction for an item's pipeline position. */
export function pipelineProgress(status: string, step: string | null): { label: string; frac: number } {
  if (status === "ready") return { label: "Understood", frac: 1 };
  if (status === "failed") return { label: "Couldn't finish", frac: 1 };
  if (status === "queued") return { label: "Waiting its turn", frac: 0.04 };
  const i = STEPS.indexOf((step || "fetch") as (typeof STEPS)[number]);
  const idx = i < 0 ? 0 : i;
  return { label: LABEL[STEPS[idx]] ?? "Processing", frac: (idx + 0.5) / STEPS.length };
}

/** Whether the share screen can show the result: ready, or still refining (checking, analysing the edit, filing)
 *  but already with a summary or key points — notes land well before the item is marked ready. */
export function hasNotes(r: { status: string; summary?: string | null; insights?: InsightT[] } | null | undefined): boolean {
  if (!r || r.status === "failed" || r.status === "queued") return false;
  return r.status === "ready" || !!r.summary?.trim() || (r.insights?.length ?? 0) > 0;
}

/** Up to `n` key points, core first, keeping the original order within each weight. */
export function topInsights(insights: InsightT[], n = 3): InsightT[] {
  const rank = { core: 0, supporting: 1, trivia: 2 } as const;
  return insights.map((x, i) => ({ x, i })).sort((a, b) => rank[a.x.importance] - rank[b.x.importance] || a.i - b.i)
    .slice(0, n).map((o) => o.x);
}
