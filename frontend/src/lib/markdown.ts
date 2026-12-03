/**
 * A remark plugin for Claude's answers (rendered by react-markdown in components/Markdown.tsx):
 * - `[n]` citations become their own nodes (rendered as `<button data-cite="n">`),
 * - a citation never wraps onto a line by itself: the word before it, the citation(s) and any punctuation right after
 *   are wrapped in one `whitespace-nowrap` span,
 * - while an answer streams, text is cut at the chunk boundaries (absolute source offsets) into `<x-chunk>` pieces;
 *   pieces that arrived recently get the `fresh` class so they fade in. Already-shown pieces keep their React keys.
 */
import type { Parent, Root, Text } from "mdast";

type Any = { type: string; value?: string; children?: Any[]; position?: Text["position"]; data?: Record<string, unknown>; [k: string]: unknown };

export type CiteOptions = { bounds?: number[]; freshFrom?: number };

const CITE = /\[(\d{1,2})\]/g;

/** Offsets for a text node, but only when its value maps 1:1 onto the source (no escapes / entities). */
function startOf(t: Any): number | null {
  const s = t.position?.start.offset, e = t.position?.end.offset;
  return s != null && e != null && e - s === (t.value ?? "").length ? s : null;
}

function text(value: string, start: number | null): Any {
  const t: Any = { type: "text", value };
  if (start != null) {
    t.position = { start: { line: 0, column: 0, offset: start }, end: { line: 0, column: 0, offset: start + value.length } };
  }
  return t;
}

const cite = (n: number): Any => ({
  type: "cite", n, data: { hName: "button", hProperties: { dataCite: n } }, children: [{ type: "text", value: String(n) }],
});

const isCite = (n: Any | undefined) => n?.type === "cite";
const isBlankText = (n: Any | undefined) => n?.type === "text" && !(n.value ?? "").trim();

/** Split a text node into text + cite nodes. */
function splitText(t: Any): Any[] {
  const v = t.value ?? "";
  if (!CITE.test(v)) { CITE.lastIndex = 0; return [t]; }
  CITE.lastIndex = 0;
  const base = startOf(t);
  const out: Any[] = [];
  let last = 0;
  for (const m of v.matchAll(CITE)) {
    const i = m.index ?? 0;
    if (i > last) out.push(text(v.slice(last, i), base == null ? null : base + last));
    out.push(cite(Number(m[1])));
    last = i + m[0].length;
  }
  if (last < v.length) out.push(text(v.slice(last), base == null ? null : base + last));
  return out;
}

/** Keep "word[1][2]," together. */
function glue(children: Any[]): Any[] {
  const xs = [...children];
  const out: Any[] = [];
  for (let i = 0; i < xs.length; i++) {
    const p = xs[i];
    if (isCite(p) || !isCite(xs[i + 1])) { out.push(p); continue; }
    const group: Any[] = [];
    if (p.type === "text") {
      const v = p.value ?? "";
      const m = v.match(/^([\s\S]*?)(\S*)\s*$/)!; // the space before a citation goes (the chip has its own margin)
      const s = startOf(p);
      if (m[1]) out.push(text(m[1], s));
      if (m[2]) group.push(text(m[2], s == null ? null : s + m[1].length));
    } else group.push(p); // **bold**, `code`, a link … right before the citation
    // the citation(s), allowing "[1] [2]"
    while (isCite(xs[i + 1]) || (isBlankText(xs[i + 1]) && isCite(xs[i + 2]))) { i++; group.push(xs[i]); }
    const after = xs[i + 1];
    if (after?.type === "text") {
      const v = after.value ?? "";
      const punct = v.match(/^\S*/)![0];
      if (punct) {
        const s = startOf(after);
        group.push(text(punct, s));
        xs[i + 1] = text(v.slice(punct.length), s == null ? null : s + punct.length);
        if (!xs[i + 1].value) xs.splice(i + 1, 1);
      }
    }
    out.push({ type: "citeGroup", data: { hName: "span", hProperties: { className: ["whitespace-nowrap"] } }, children: group });
  }
  return out;
}

/** Cut text at streamed-chunk boundaries; every piece becomes an <x-chunk> so keys stay stable as text arrives. */
function chunk(t: Any, bounds: number[], freshFrom: number): Any[] {
  const v = t.value ?? "";
  const s = startOf(t);
  if (!v) return [t];
  const wrap = (value: string, at: number | null): Any => ({
    type: "chunk", data: { hName: "x-chunk", hProperties: at != null && at >= freshFrom ? { className: ["fresh"] } : {} },
    children: [{ type: "text", value }],
  });
  if (s == null) return [wrap(v, null)];
  const end = s + v.length;
  const cuts = [s, ...bounds.filter((b) => b > s && b < end), end];
  const out: Any[] = [];
  for (let i = 0; i < cuts.length - 1; i++) {
    if (cuts[i + 1] > cuts[i]) out.push(wrap(v.slice(cuts[i] - s, cuts[i + 1] - s), cuts[i]));
  }
  return out;
}

function walk(node: Any, f: (children: Any[]) => Any[], skip: Set<string>) {
  if (!node.children || skip.has(node.type)) return;
  node.children = f(node.children);
  for (const c of node.children) walk(c, f, skip);
}

export function remarkCitations(opts: CiteOptions = {}) {
  return (tree: Root) => {
    const root = tree as unknown as Any;
    walk(root, (cs) => glue(cs.flatMap((c) => (c.type === "text" ? splitText(c) : [c]))), new Set(["cite", "citeGroup", "code", "inlineCode"]));
    if (opts.bounds) {
      const bounds = opts.bounds, from = opts.freshFrom ?? 0;
      walk(root, (cs) => cs.flatMap((c) => (c.type === "text" ? chunk(c, bounds, from) : [c])), new Set(["cite", "chunk", "code", "inlineCode"]));
    }
    return tree as Root & Parent;
  };
}

/**
 * While streaming, an opening `**` without its partner would flash as literal stars. Swap the stray pair for two
 * zero-width spaces (same length, so source offsets — and chunk boundaries — still line up).
 */
export function hideOpenBold(src: string): string {
  const all = [...src.matchAll(/\*\*/g)];
  if (all.length % 2 === 0) return src;
  const i = all[all.length - 1].index ?? 0;
  return src.slice(0, i) + "​​" + src.slice(i + 2);
}

/** Where the "fresh" (fading-in) part of a streamed answer starts: the last three chunks. */
export const freshStart = (bounds: number[]) => (bounds.length > 3 ? bounds[bounds.length - 3] : 0);

/** The [n] citation numbers that appear in a piece of Claude-written text. */
export function citedNumbers(text: string): Set<number> {
  return new Set([...text.matchAll(CITE)].map((m) => Number(m[1])));
}

/**
 * Stored writing (digests, past answers) can cite saves that were deleted since: the server drops those citations, and
 * a citation without a save to open is useless. Keep only citations that lead somewhere, and remove the [n] markers
 * (and the space before them) that no longer have one, so readers never see a bare "[7]".
 */
export function liveCitations<C extends { n: number; reel_id?: number | null }>(text: string, citations: C[]): { text: string; citations: C[] } {
  const live = citations.filter((c) => c.reel_id != null && c.reel_id > 0);
  const keep = new Set(live.map((c) => c.n));
  const out = text.replace(/[ \t]*\[(\d{1,2})\]/g, (m, n) => (keep.has(Number(n)) ? m : ""));
  return { text: out, citations: live };
}
