/** Plain-text versions of what Scrollback made, for the share sheet or the clipboard: they land in Messages, Notes,
 *  Slack or an email, so no markdown symbols, just readable text with the source attached. */
import type { Citation, InsightT } from "./api";
import { citedSources } from "./ask";
import { fmtTime } from "./ux";

type Technique = { name: string; how_to?: string | null };

/** An item's notes: title, link, summary, the key points (minus ones marked not useful) and how it was made. */
export function itemNotes(r: {
  title: string | null; url: string | null; summary: string | null; insights: InsightT[]; techniques?: Technique[];
}): string {
  const out: string[] = [];
  if (r.title) out.push(r.title.trim());
  if (r.url) out.push(r.url);
  if (r.summary) out.push("", r.summary.trim());
  const points = r.insights.filter((p) => p.feedback !== "not_useful");
  if (points.length) {
    out.push("", "Key points");
    points.forEach((p, i) => {
      out.push(`${i + 1}. ${p.text.trim()}${p.at_s != null ? ` (${fmtTime(p.at_s)})` : ""}`);
      if (p.kind === "tactic" && p.try_it) out.push(`   Try it: ${p.try_it.trim()}`);
    });
  }
  const tech = (r.techniques ?? []).filter((t) => t.name);
  if (tech.length) {
    out.push("", "How it was made");
    for (const t of tech) out.push(`- ${t.name.trim()}${t.how_to ? `: ${t.how_to.trim()}` : ""}`);
  }
  return out.join("\n").trim();
}

/** Markdown an answer may contain, reduced to plain text: bold/italic markers, headings and link syntax. */
export function plainText(md: string): string {
  return md
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*(.+?)\*\*|__(.+?)__/g, "$1$2")
    .replace(/(^|[\s(])[*_]([^*_\n]+)[*_](?=[\s).,;:!?]|$)/gm, "$1$2")
    .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, "$1 ($2)")
    .replace(/^\s*[*+]\s+/gm, "- ")
    .trim();
}

/** An Ask answer with its question and the saves it cites, numbered to match the [n] markers. */
export function answerText(question: string | null, content: string, citations: Citation[]): string {
  const out: string[] = [];
  if (question) out.push(question.trim(), "");
  out.push(plainText(content));
  const used = citedSources(content, citations);
  if (used.length) {
    out.push("", "From my saves:");
    for (const c of used) out.push(`[${c.n}] ${c.title}${c.creator_handle ? ` (@${c.creator_handle.replace(/^@/, "")})` : ""}`);
  }
  return out.join("\n");
}

/** The system share sheet where there is one, else the clipboard. */
export async function shareText(title: string, text: string): Promise<"shared" | "copied" | "cancelled"> {
  if (typeof navigator !== "undefined" && navigator.share) {
    try { await navigator.share({ title, text }); return "shared"; }
    catch (e) { if ((e as Error)?.name === "AbortError") return "cancelled"; /* not allowed here: fall back */ }
  }
  await navigator.clipboard.writeText(text);
  return "copied";
}
