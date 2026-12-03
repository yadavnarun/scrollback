/** Ask helpers: starter questions built from the owner's library, and the chunk maths for fading in streamed text. */
import type { Citation, ReelCard, Topic } from "./api";
import { citedNumbers } from "./markdown";

export type Suggestion = { over: string; q: string; hue?: string };

/** Four starter cards: the biggest topic, the latest save, saved hooks, and next-video ideas from this week. */
export function buildSuggestions(topics: Pick<Topic, "name" | "count">[], recent: Pick<ReelCard, "title" | "source_title" | "status">[]): Suggestion[] {
  const out: Suggestion[] = [];
  const top = [...topics].sort((a, b) => b.count - a.count);
  if (top[0]) out.push({ over: top[0].name, q: `What have I learned about ${topicPhrase(top[0].name)}?`, hue: top[0].name });
  const latest = recent.find((r) => r.status === "ready" && (r.title || r.source_title));
  if (latest) {
    const t = (latest.title || latest.source_title)!.replace(/\s+/g, " ").trim();
    out.push({ over: "Latest save", q: `What's the big idea in “${t.length > 60 ? t.slice(0, 57).trimEnd() + "…" : t}”?` });
  } else if (top[1]) {
    out.push({ over: top[1].name, q: `What have I learned about ${topicPhrase(top[1].name)}?`, hue: top[1].name });
  }
  out.push({ over: "For your content", q: "What hooks have I saved?" });
  out.push({ over: "This week", q: "Ideas for my next video from this week's saves" });
  return out.slice(0, 4);
}

export type Span = { key: number; text: string; fresh: boolean };

/**
 * Split a piece of streamed text that starts at absolute offset `start` at the token boundaries `bounds`
 * (absolute offsets where each streamed chunk began). Spans starting at or after `freshFrom` are new and fade in.
 * Keys are absolute offsets so React keeps already-shown spans mounted.
 */
export function chunkSpans(text: string, start: number, bounds: number[], freshFrom: number): Span[] {
  const end = start + text.length;
  const cuts = [start, ...bounds.filter((b) => b > start && b < end), end];
  const out: Span[] = [];
  for (let i = 0; i < cuts.length - 1; i++) {
    if (cuts[i + 1] > cuts[i]) out.push({ key: cuts[i], text: text.slice(cuts[i] - start, cuts[i + 1] - start), fresh: cuts[i] >= freshFrom });
  }
  return out;
}

/** "Psychology" → "psychology", but names with acronyms or "&" ("AI & Dev Tools") keep their casing. */
export function topicPhrase(name: string): string {
  return /[A-Z]{2}|&/.test(name) ? name : name.toLowerCase();
}

/**
 * The sources worth showing under a finished answer: the ones it actually cites. Retrieval hands the model a few
 * candidates and some turn out irrelevant; once the answer is in, only its [n] sources earn a pill. An answer with no
 * [n] at all keeps every source (nothing to go on).
 */
export function citedSources(content: string, citations: Citation[]): Citation[] {
  const used = citedNumbers(content);
  return used.size ? citations.filter((c) => used.has(c.n)) : citations;
}
