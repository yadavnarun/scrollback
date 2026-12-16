import { useState } from "react";
import { ArrowRight, ArrowUpRight, Check, Clock, Play, Star, X } from "lucide-react";
import { Chip, errorText, toast } from "../../components/kit";
import { Button } from "../../components/ui/button";
import { req, type InsightT } from "../../lib/api";
import { langOf, matchesFilter, momentUrl, pointFilters, pointOverline, type PointFilter } from "../../lib/item";
import { cn } from "../../lib/utils";
import { buzz, fmtTime } from "../../lib/ux";

const FILTER_LABEL: Record<PointFilter, string> = { all: "All", core: "Core", tactic: "Tactics" };

type Feedback = "not_useful" | null;

const setFeedback = (id: number, feedback: Feedback) =>
  req<{ id: number; feedback: Feedback; in_recall: boolean }>(`/api/insights/${id}`, { method: "PATCH", body: JSON.stringify({ feedback }) });

/** Timestamp chip: plays the video from that moment. */
export function TimeChip({ t, onSeek, className }: { t: number; onSeek: (t: number) => void; className?: string }) {
  return (
    <button type="button" onClick={() => onSeek(t)} aria-label={`Play from ${fmtTime(t)}`}
      className={cn("relative inline-flex h-7 items-center gap-1.5 rounded-full bg-muted pr-2.5 pl-2 text-[12.5px] font-semibold text-foreground/80 tabular press",
        "after:absolute after:-inset-y-2 after:-inset-x-1 after:content-[''] hover:bg-secondary hover:text-foreground", className)}>
      <Play className="size-2.5" fill="currentColor" strokeWidth={0} />{fmtTime(t)}
    </button>
  );
}

/** A point's moment when there's nothing to play here: a link to that second of the original
 *  (YouTube), or a plain time label so a 40-minute episode still shows where each point is. */
export function TimeLabel({ t, sourceUrl, className }: { t: number; sourceUrl?: string | null; className?: string }) {
  const href = momentUrl(sourceUrl, t);
  const cls = "relative inline-flex h-7 items-center gap-1.5 rounded-full bg-muted pr-2.5 pl-2 text-[12.5px] font-semibold text-foreground/80 tabular";
  if (href) return (
    <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Open the original at ${fmtTime(t)}`}
      className={cn(cls, className, "press after:absolute after:-inset-y-2 after:-inset-x-1 after:content-[''] hover:bg-secondary hover:text-foreground")}>
      <Play className="size-2.5" fill="currentColor" strokeWidth={0} />{fmtTime(t)}<ArrowUpRight className="size-3 opacity-60" />
    </a>
  );
  return <span className={cn(cls, className, "text-muted-foreground")} aria-label={`At ${fmtTime(t)}`}><Clock className="size-3" />{fmtTime(t)}</span>;
}

/** The centrepiece: numbered key points; starred ones wear the highlighter. "Not useful" ones fade back
 *  (and teach Scrollback what to skip — see app/profile.py). */
export function KeyPoints({ points, onStar, onPractice, onSeek, sourceUrl, onPatch, canEdit = true }: {
  points: InsightT[];
  onStar: (p: InsightT) => void;
  onPractice: (p: InsightT) => void;
  onSeek?: (t: number) => void;
  /** the original's link, for moments when there's no media to seek (see TimeLabel) */
  sourceUrl?: string | null;
  /** optimistic local change to one point (the parent owns the cache) */
  onPatch: (id: number, patch: Partial<InsightT>) => void;
  /** false for a viewer: "not useful" changes the shared item, so it's hidden (stars stay — Recall is yours) */
  canEdit?: boolean;
}) {
  const [filter, setFilter] = useState<PointFilter>("all");
  const filters = pointFilters(points);
  const f = filters.includes(filter) ? filter : "all";
  const starred = points.filter((p) => p.in_recall).length;

  // Optimistic: fades at once; the server also takes it out of Recall. Undo puts it back.
  async function mark(p: InsightT, feedback: Feedback, quiet = false) {
    const before = { feedback: p.feedback ?? null, in_recall: p.in_recall };
    buzz(6);
    onPatch(p.id, { feedback, ...(feedback ? { in_recall: false } : {}) });
    try {
      const res = await setFeedback(p.id, feedback);
      onPatch(p.id, { feedback: res.feedback, in_recall: res.in_recall });
      if (quiet) return;
      if (feedback) toast("Marked not useful — you'll see fewer like it", { duration: 4000,
        action: { label: "Undo", onClick: () => mark({ ...p, ...res }, null, true) } });
      else toast("Marked useful again");
    } catch (e: any) {
      onPatch(p.id, before);
      toast(`Couldn't save that — ${errorText(e)}`);
    }
  }

  return (
    <section aria-label="Key points">
      <div className="mt-9 mb-2 flex items-baseline gap-2">
        <h2 className="font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">Key points</h2>
        <span className="text-meta font-semibold text-subtle-foreground tabular">{points.length}</span>
        <span className={cn("ml-auto inline-flex items-center gap-1.5 self-center text-meta font-semibold", starred ? "text-marker-ink" : "text-subtle-foreground")}>
          <Star className={cn("size-3.5", starred && "fill-marker")} strokeWidth={2} />
          {starred ? `${starred} in Recall` : "Star to remember"}
        </span>
      </div>
      {filters.length > 0 && (
        <div className="mb-1 flex gap-1.5" role="group" aria-label="Filter key points">
          {filters.map((k) => <Chip key={k} size="sm" pressed={f === k} onClick={() => setFilter(k)}>{FILTER_LABEL[k]}</Chip>)}
        </div>
      )}
      <ol className="list-none">
        {points.map((p, i) => {
          if (!matchesFilter(p, f)) return null;
          const over = pointOverline(p);
          const meh = p.feedback === "not_useful";
          const core = p.importance === "core", trivia = p.importance === "trivia";
          return (
            <li key={p.id} className={cn("grid animate-rise grid-cols-[30px_minmax(0,1fr)_40px] gap-x-2 border-t border-border py-4 first:border-t-0",
              meh && "[&>*]:opacity-50")} style={{ animationDelay: `${Math.min(i, 8) * 24}ms` }}>
              <span aria-hidden className={cn("font-display text-[26px] leading-[28px] font-semibold tracking-[-0.04em] tabular",
                p.in_recall ? "text-marker-ink" : "text-subtle-foreground/70", trivia && "text-[20px]")}>{i + 1}</span>
              <div className="min-w-0">
                {over && <div className={cn("eyebrow mb-1", core && "text-foreground")}>{over}</div>}
                <p lang={langOf(p.text)} className={cn("font-serif text-reading text-pretty [&:lang(hi)]:leading-[31px]",
                  core && "font-[560]", trivia && "text-base leading-[25px] text-muted-foreground", p.in_recall && "text-foreground",
                  meh && "line-through decoration-subtle-foreground decoration-1")}>
                  <span className={cn("rounded-[3px] bg-[linear-gradient(var(--marker-soft),var(--marker-soft))] bg-no-repeat [box-decoration-break:clone] [-webkit-box-decoration-break:clone]",
                    "-mx-0.5 bg-[position:0_88%] px-0.5 transition-[background-size] duration-300 ease-out-quint",
                    p.in_recall && !meh ? "bg-[length:100%_0.8em]" : "bg-[length:0%_0.8em]")}>{p.text}</span>
                </p>
                {p.at_s != null || meh ? (
                  <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                    {p.at_s != null && (onSeek ? <TimeChip t={p.at_s} onSeek={onSeek} /> : <TimeLabel t={p.at_s} sourceUrl={sourceUrl} />)}
                    {meh && canEdit && (
                      <button type="button" aria-pressed onClick={() => mark(p, null)}
                        className="relative text-[12.5px] font-semibold text-muted-foreground after:absolute after:-inset-x-1.5 after:-inset-y-3 after:content-[''] hover:text-foreground">
                        Marked not useful · <span className="underline underline-offset-2">Undo</span>
                      </button>
                    )}
                  </div>
                ) : null}
                {p.kind === "tactic" && p.try_it && !meh && (
                  <div className="mt-3 rounded-xl bg-muted/70 px-3.5 pt-3 pb-2.5">
                    <div className="eyebrow">Try it</div>
                    <p lang={langOf(p.try_it)} className="mt-1 font-serif text-base leading-[25px] text-foreground/85 text-pretty">{p.try_it}</p>
                    {p.practicing
                      ? <span className="mt-1.5 inline-flex h-9 items-center gap-1.5 text-sm font-semibold text-success"><Check className="size-4" strokeWidth={2.5} />On this week's list</span>
                      : <Button size="sm" variant="ghost" className="group/try mt-1 -ml-3 text-foreground" onClick={() => onPractice(p)}>
                          Try this week<ArrowRight className="text-muted-foreground transition-transform duration-200 group-hover/try:translate-x-0.5 group-active/try:translate-x-1" />
                        </Button>}
                  </div>
                )}
              </div>
              <div className="-mt-2.5 -mr-2 flex flex-col items-center">
                <button type="button" aria-pressed={p.in_recall} aria-label={p.in_recall ? "Remove from Recall" : "Add to Recall"} onClick={() => onStar(p)}
                  className={cn("grid size-11 place-items-center rounded-full transition-[transform,color,background-color] duration-150 ease-out-quint active:scale-[0.86] hover:bg-muted",
                    p.in_recall ? "text-marker-ink" : "text-subtle-foreground hover:text-foreground")}>
                  <Star className={cn("size-[22px] transition-transform duration-300 ease-out-quint", p.in_recall && "-rotate-12 fill-marker")} strokeWidth={p.in_recall ? 2 : 1.75} />
                </button>
                {!meh && canEdit && (
                  <button type="button" aria-label="Not useful" title="Not useful" onClick={() => mark(p, "not_useful")}
                    className="-mt-1 grid size-11 place-items-center rounded-full text-subtle-foreground opacity-60 transition-[opacity,transform] duration-150 hover:opacity-100 focus-visible:opacity-100 active:scale-[0.86]">
                    <X className="size-[15px]" strokeWidth={2} />
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
