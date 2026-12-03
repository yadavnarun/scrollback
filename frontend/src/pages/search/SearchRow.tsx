import { Link } from "react-router-dom";
import { at, Dots, Thumb, TopicTag } from "../../components/kit";
import type { ReelCard } from "../../lib/api";
import { langOf } from "../../lib/item";
import { highlight, snippetWindow } from "../../lib/search";
import { timeAgo } from "../../lib/util";

const MATCH_LABEL: Record<string, string> = {
  insight: "key point", summary: "summary", note: "your note", screen: "on-screen text", caption: "caption", craft: "how it's made",
  transcript: "transcript", body: "text", title: "title",
};

/** Highlighted runs of `text` (marker yellow: search hits are what you asked to find again). */
export function Hl({ text, terms }: { text: string; terms: string[] }) {
  return <>{highlight(text, terms).map((s, i) => (s.hit
    ? <mark key={i} className="rounded-[3px] bg-marker-soft px-px text-inherit [box-decoration-break:clone] [-webkit-box-decoration-break:clone]">{s.text}</mark>
    : <span key={i}>{s.text}</span>))}</>;
}

/** rows are full-bleed inside the page gutter (same anatomy as kit's ItemRow) */
const ROW = "group/row relative flex min-h-20 gap-3.5 px-(--gutter) py-3.5 transition-colors duration-150 active:bg-muted/70 hover:bg-muted/40 " +
  "[content-visibility:auto] [contain-intrinsic-size:auto_120px] " +
  "[&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+74px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

/** A search result: title, the matching passage with the match highlighted, and where it matched. */
export function SearchRow({ r, terms, onOpen }: { r: ReelCard; terms: string[]; onOpen?: () => void }) {
  const title = r.title || r.source_title || "Untitled save";
  const snip = r.snippet ? snippetWindow(r.snippet, terms) : null;
  return (
    <Link to={`/reels/${r.id}`} state={{ card: r }} viewTransition className={ROW} onClick={onOpen}>
      <Thumb r={{ ...r, title }} />
      <div className="min-w-0 flex-1">
        <div lang={langOf(title)}
          className="line-clamp-2 font-display text-[17px] leading-[22px] font-semibold tracking-[-0.014em] text-foreground [&:lang(hi)]:font-sans [&:lang(hi)]:leading-[26px]">
          <Hl text={title} terms={terms} />
        </div>
        {snip ? (
          <p lang={langOf(snip)} className="mt-1 line-clamp-3 font-serif text-[15px] leading-[22px] text-foreground/80 [&:lang(hi)]:leading-[26px]">
            <Hl text={snip} terms={terms} />
          </p>
        ) : r.summary && <p lang={langOf(r.summary)} className="mt-1 line-clamp-2 text-sm leading-[19px] text-muted-foreground">{r.summary}</p>}
        <Dots className="mt-2">
          {r.match && <span className="font-semibold text-foreground/70">in {MATCH_LABEL[r.match] || r.match}</span>}
          {r.topics[0] && <TopicTag t={r.topics[0]} />}
          {r.creator_handle && <span className="truncate">{at(r.creator_handle, r.kind)}</span>}
          <span className="tabular">{timeAgo(r.created_at)}</span>
        </Dots>
      </div>
    </Link>
  );
}
