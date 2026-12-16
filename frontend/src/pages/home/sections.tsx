import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, ArrowLeft, ArrowRight, Check, ChevronRight, ClipboardPaste, Flame, ImagePlus, Share2, Smartphone } from "lucide-react";
import { ItemRow, List, Logo, Mark, SampleTag, SectionLabel, Thumb, TopicTag, at } from "../../components/kit";
import { Button, buttonVariants } from "../../components/ui/button";
import { Carousel, CarouselContent, CarouselItem, type CarouselApi } from "../../components/ui/carousel";
import { Skeleton } from "../../components/ui/skeleton";
import type { ReelCard } from "../../lib/api";
import { isHindi, nextDueLabel, pastLabel, practiceSummary, type CardWithInsight, type TodayData } from "../../lib/today";
import { timeAgo } from "../../lib/util";
import { cn } from "../../lib/utils";
import { weekLabel } from "./week";

type PracticeStatus = "done" | "dropped" | "later";

const titleOf = (r: ReelCard) => r.title || r.source_title || "Untitled";
const lang = (s: string | null | undefined) => (isHindi(s) ? "hi" : undefined);
const CARD = "rounded-2xl border border-border bg-card shadow-card dark:border-transparent";
/** rows that draw their own inset hairline from the second one on */
const RULED = "relative [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-(--gutter) [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

/* ============================================================================================
 * Lead: Recall
 * ========================================================================================== */

/** The lead story: cards due → Start (the screen's one coral thing), or a calm "all caught up". */
export function RecallCard({ recall }: { recall: TodayData["recall"] }) {
  const { due } = recall;
  if (due > 0) {
    const mins = Math.max(1, Math.round((due * 12) / 60));
    return (
      <Link to="/recall" className={cn(CARD, "group flex items-center gap-4 p-4 pl-5 press active:bg-muted/50")}>
        <span className="tabular font-serif text-[56px] leading-[52px] font-medium tracking-[-0.04em] text-foreground">{due}</span>
        <span className="min-w-0 flex-1">
          <span className="block font-display text-heading font-semibold">card{due > 1 ? "s" : ""} to recall</span>
          <span className="mt-0.5 flex items-center gap-2 text-meta font-medium text-muted-foreground">
            <span className="inline-flex gap-[3px]" aria-hidden>
              {Array.from({ length: Math.min(due, 8) }, (_, i) => <i key={i} className="h-2.5 w-1.5 rounded-[2px] bg-marker" />)}
            </span>
            about {mins} min
          </span>
          {(recall.streak?.days ?? 0) >= 2 && !recall.streak?.today && (
            <span className="mt-1 flex items-center gap-1 text-meta font-semibold text-marker-ink">
              <Flame className="size-3.5 flex-none" strokeWidth={2.25} />Keep your {recall.streak!.days}-day streak
            </span>
          )}
        </span>
        <span className={cn(buttonVariants(), "pointer-events-none px-5 group-active:scale-[0.97]")}>Start</span>
      </Link>
    );
  }
  return (
    <Link to="/recall" className="flex min-h-14 items-center gap-3.5 rounded-2xl bg-muted/60 px-4 py-3 press active:bg-muted">
      <span className="grid size-9 flex-none place-items-center rounded-full bg-success/14 text-success"><Check className="size-[18px]" strokeWidth={2.25} /></span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">All caught up</span>
        <span className="block text-meta text-muted-foreground">{nextDueLabel(recall.next_due_at)}</span>
        {recall.streak?.today && recall.streak.days >= 2 && (
          <span className="mt-0.5 flex items-center gap-1 text-meta font-semibold text-marker-ink">
            <Flame className="size-3.5 flex-none" strokeWidth={2.25} />{recall.streak.days}-day streak
          </span>
        )}
      </span>
      {recall.total > 0 && <span className="inline-flex items-center text-sm font-semibold text-muted-foreground">Practise<ChevronRight className="size-4" /></span>}
    </Link>
  );
}

export function LeadSkeleton() {
  return (
    <div className={cn(CARD, "flex items-center gap-4 p-4 pl-5")} aria-busy="true" aria-label="Loading">
      <Skeleton className="h-[52px] w-9" />
      <div className="flex-1"><Skeleton className="h-5 w-1/2" /><Skeleton className="mt-2 h-3.5 w-1/3" /></div>
      <Skeleton className="h-11 w-20 rounded-xl" />
    </div>
  );
}

/* ============================================================================================
 * Your week (digest teaser) + needs attention
 * ========================================================================================== */

/** The weekly write-up, set like a newspaper teaser between two rules. */
export function WeekTeaser({ digest }: { digest: NonNullable<TodayData["digest"]> }) {
  return (
    <Link to="/digest" className="group mt-5 flex items-center gap-4 border-y border-border py-4 press active:opacity-70">
      <span className="min-w-0 flex-1">
        <span className="eyebrow tabular block">Your week · {weekLabel(digest.week_start)}</span>
        <span className="mt-1 block font-serif text-[19px] leading-[26px] font-medium tracking-[-0.01em] text-foreground text-pretty">
          {digest.item_count} save{digest.item_count === 1 ? "" : "s"}, boiled down to the few ideas worth keeping.
        </span>
      </span>
      <span className="grid size-10 flex-none place-items-center rounded-full bg-muted text-foreground transition-transform duration-200 ease-out-quint group-hover:translate-x-0.5">
        <ArrowRight className="size-[18px]" />
      </span>
    </Link>
  );
}

export function NeedsAttention({ n }: { n: number }) {
  return (
    <Link to="/list?status=failed" className="mt-3 flex min-h-11 items-center gap-2.5 rounded-xl bg-destructive/10 px-3.5 text-sm font-semibold text-destructive press">
      <AlertCircle className="size-[18px] flex-none" />
      <span className="flex-1">{n} save{n > 1 ? "s" : ""} need{n > 1 ? "" : "s"} attention</span>
      <ChevronRight className="size-4" />
    </Link>
  );
}

/* ============================================================================================
 * Just understood: an Embla rail of small cards, the key point is the headline
 * ========================================================================================== */

export function JustUnderstood({ items }: { items: CardWithInsight[] }) {
  const [api, setApi] = useState<CarouselApi>();
  const [edges, setEdges] = useState({ prev: false, next: true });
  if (!items.length) return null;
  const sync = (a: CarouselApi) => a && setEdges({ prev: a.canScrollPrev(), next: a.canScrollNext() });
  const onApi = (a: CarouselApi) => {
    if (!a || a === api) return;
    setApi(a); sync(a);
    a.on("select", sync).on("reInit", sync).on("scroll", sync);
  };
  const nav = "hidden size-9 rounded-full md:inline-flex";
  return (
    <div>
      <div className="mt-9 mb-2.5 flex items-center gap-2">
        <h2 id="ju-h" className="font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">Just understood</h2>
        <span className="tabular text-meta font-semibold text-subtle-foreground">{items.length}</span>
        <span className="flex-1" />
        <Button variant="ghost" size="icon-sm" className={nav} aria-label="Previous" disabled={!edges.prev} onClick={() => api?.scrollPrev()}><ArrowLeft className="size-4" /></Button>
        <Button variant="ghost" size="icon-sm" className={nav} aria-label="Next" disabled={!edges.next} onClick={() => api?.scrollNext()}><ArrowRight className="size-4" /></Button>
      </div>
      <Carousel setApi={onApi} opts={{ align: "start", containScroll: "trimSnaps", skipSnaps: true }} aria-label="Just understood"
        className={cn("-mx-(--gutter) md:mx-0", edges.next && "md:[mask-image:linear-gradient(90deg,black_86%,transparent)]")}>
        <CarouselContent className="-ml-0 pb-2 pl-[calc(var(--gutter)-12px)] md:-ml-3 md:pl-0">
          {items.map((r) => (
            <CarouselItem key={r.id} className="basis-[min(264px,76%)] pl-3 last:mr-(--gutter) md:basis-[264px] md:last:mr-0">
              <JuCard r={r} />
            </CarouselItem>
          ))}
        </CarouselContent>
      </Carousel>
    </div>
  );
}

function JuCard({ r }: { r: CardWithInsight }) {
  const text = r.core_insight || r.summary;
  const t = r.topics[0];
  return (
    <Link to={`/reels/${r.id}`} state={{ card: r }} viewTransition draggable={false}
      className={cn(CARD, "flex h-full flex-col p-4 select-none press active:bg-muted/50")}>
      <div className="flex items-center gap-2 text-meta font-medium text-muted-foreground">
        <span className="flex min-w-0">{t ? <TopicTag t={t} link={false} /> : "Saved"}</span>
        {r.sample && <SampleTag />}
        <span className="ml-auto flex-none tabular whitespace-nowrap text-subtle-foreground">{timeAgo(r.created_at)}</span>
      </div>
      {text && <p className="mt-2.5 mb-4 line-clamp-5 font-serif text-[16.5px] leading-6 text-foreground text-pretty [&:lang(hi)]:line-clamp-4 [&:lang(hi)]:leading-[29px]" lang={lang(text)}>{text}</p>}
      <div className="mt-auto flex items-center gap-2.5 border-t border-border pt-3">
        <Thumb r={{ ...r, title: titleOf(r) }} className="h-10 w-[30px] rounded-md [&_.glyph]:hidden" />
        <span className="line-clamp-2 min-w-0 flex-1 text-[13px] leading-[17px] font-semibold text-foreground/80" lang={lang(titleOf(r))}>{titleOf(r)}</span>
      </div>
    </Link>
  );
}

/* ============================================================================================
 * Try this week (practice)
 * ========================================================================================== */

export function Practice({ list, onPractice }: { list: TodayData["practice"]; onPractice: (id: number, s: PracticeStatus) => void }) {
  const pr = practiceSummary(list);
  if (!pr.current) return null;
  const cur = pr.current;
  const text = cur.try_it || cur.text;
  return (
    <section aria-labelledby="pr-h">
      <SectionLabel className="mb-0"><span id="pr-h">Try this week</span></SectionLabel>
      <div className="mt-2.5 rounded-2xl bg-muted/70 p-4 pb-2">
        {(pr.more > 0 || pr.used > 0) && (
          <div className="mb-1.5 tabular text-meta font-semibold text-muted-foreground">
            {pr.used > 0 && `${pr.used} used`}{pr.used > 0 && pr.more > 0 && " · "}{pr.more > 0 && `${pr.more} more lined up`}
          </div>
        )}
        <p className="font-serif text-[18px] leading-[27px] text-foreground text-pretty [&:lang(hi)]:leading-[31px]" lang={lang(text)}>{text}</p>
        <Link to={`/reels/${cur.reel_id}`} className="relative mt-1 inline-block py-1.5 text-meta font-medium text-muted-foreground after:absolute after:-inset-y-2 after:inset-x-0 after:content-[''] hover:text-foreground">
          from <span className="font-semibold">{cur.reel_title || "a save"}</span>
        </Link>
        <div className="-mx-1.5 mt-1 flex items-center gap-1">
          <Button size="sm" variant="ink" className="h-11 sm:h-9" onClick={() => onPractice(cur.id, "done")}><Check />Used it</Button>
          <Button size="sm" variant="ghost" className="h-11 sm:h-9" onClick={() => onPractice(cur.id, "later")}>Later</Button>
          <Button size="sm" variant="ghost" className="h-11 sm:h-9" onClick={() => onPractice(cur.id, "dropped")}>Drop</Button>
        </div>
      </div>
    </section>
  );
}

/* ============================================================================================
 * New connection
 * ========================================================================================== */

/** Two saves joined by a thread, and the sentence that links them. */
export function Connection({ c }: { c: NonNullable<TodayData["connection"]> }) {
  const side = (r: ReelCard) => (
    <div className="flex items-center gap-3">
      <Thumb r={{ ...r, title: titleOf(r) }} className="h-14 w-[42px] rounded-lg" />
      <div className="min-w-0 flex-1">
        <div className="line-clamp-2 font-display text-[15px] leading-5 font-semibold tracking-[-0.01em] [&:lang(hi)]:font-sans" lang={lang(titleOf(r))}>{titleOf(r)}</div>
        <div className="mt-0.5 truncate text-meta text-muted-foreground">{r.topics[0]?.name}{r.creator_handle && <> · {at(r.creator_handle, r.kind)}</>}</div>
      </div>
    </div>
  );
  return (
    <section aria-labelledby="cn-h">
      <SectionLabel><span id="cn-h">New connection</span></SectionLabel>
      <Link to={`/reels/${c.a.id}`} state={{ card: c.a }} viewTransition className={cn(CARD, "block p-4 press active:bg-muted/50")}>
        {side(c.a)}
        {/* the thread between them */}
        <div className="flex h-7 items-center" aria-hidden>
          <span className="relative ml-[20px] h-full w-px bg-border before:absolute before:top-1/2 before:-left-[3px] before:size-[7px] before:-translate-y-1/2 before:rounded-full before:border before:border-border before:bg-card before:content-['']" />
          <span className="ml-[30px] text-2xs font-semibold tracking-[0.09em] text-subtle-foreground uppercase">connects to</span>
        </div>
        {side(c.b)}
        <p className="mt-4 border-t border-border pt-3.5 font-serif text-[17px] leading-[26px] text-foreground text-pretty [&:lang(hi)]:leading-[30px]" lang={lang(c.reason)}>{c.reason}</p>
      </Link>
    </section>
  );
}

/* ============================================================================================
 * From your past
 * ========================================================================================== */

/** Older saves to bump into again: a dateline, the title and one key point set as a quote. */
export function FromPast({ items }: { items: TodayData["past"] }) {
  if (!items.length) return null;
  return (
    <section aria-labelledby="fp-h">
      <SectionLabel className="mb-1"><span id="fp-h">From your past</span></SectionLabel>
      <List>
        {items.map((r) => (
          <Link key={r.id} to={`/reels/${r.id}`} state={{ card: r }} viewTransition
            className={cn(RULED, "flex gap-3.5 px-(--gutter) py-3.5 transition-colors active:bg-muted/70 hover:bg-muted/40")}>
            <div className="min-w-0 flex-1">
              <div className={cn("eyebrow tabular", r.on_this_day && "text-foreground")}>{pastLabel(r.created_at, r.on_this_day)}{r.unopened && " · not opened yet"}</div>
              <div className="mt-1 line-clamp-2 font-display text-[17px] leading-[22px] font-semibold tracking-[-0.014em] [&:lang(hi)]:font-sans" lang={lang(titleOf(r))}>{titleOf(r)}</div>
              {r.core_insight && (
                <p className="mt-1.5 line-clamp-3 font-serif text-[15px] leading-[22px] text-muted-foreground italic" lang={lang(r.core_insight)}>
                  “{r.core_insight}”
                </p>
              )}
            </div>
            <Thumb r={{ ...r, title: titleOf(r) }} className="h-16 w-12" />
          </Link>
        ))}
      </List>
    </section>
  );
}

/* ============================================================================================
 * The feed, grouped by day
 * ========================================================================================== */

export function Feed({ groups, done, total, onChanged, title = "Everything you saved" }: {
  groups: { label: string; items: ReelCard[] }[]; done: boolean; total: number | null; onChanged: () => void; title?: string;
}) {
  if (!groups.length) return null;
  return (
    <section aria-labelledby="feed-h">
      <SectionLabel count={total ?? undefined} more={{ to: "/browse", label: "Browse" }} className="mb-0">
        <span id="feed-h">{title}</span>
      </SectionLabel>
      {groups.map((g, gi) => (
        <div key={g.label}>
          <div className="sticky top-0 z-[4] -mx-(--gutter) flex items-center gap-3 bg-background px-(--gutter) pt-[max(14px,env(safe-area-inset-top))] pb-1.5">
            <span className="eyebrow tabular">{g.label}{(gi < groups.length - 1 || done) && <span className="text-subtle-foreground"> · {g.items.length}</span>}</span>
            <span className="h-px flex-1 bg-border" />
          </div>
          <List>{g.items.map((r) => <ItemRow key={r.id} r={r} onChanged={onChanged} />)}</List>
        </div>
      ))}
    </section>
  );
}

/* ============================================================================================
 * First run: teach the share sheet
 * ========================================================================================== */

const APPS = [
  { name: "Messages", hue: "tc-sky" }, { name: "Drive", hue: "tc-lime" }, { name: "Scrollback", hue: "" }, { name: "Notes", hue: "tc-tangerine" },
];

/** No saves yet: how sharing from the phone works, with a little share sheet, and the add-sheet CTA. */
export function FirstRun({ onAdd, onSample, addingSample }: { onAdd: () => void; onSample?: () => void; addingSample?: boolean }) {
  return (
    <section className="animate-rise pt-4" aria-labelledby="fr-h">
      <Logo size="lg" className="mb-7" />
      <h2 id="fr-h" className="font-display text-title font-semibold text-balance">Save it once.<br />Get it back when it matters.</h2>
      <p className="mt-3 max-w-[36ch] font-serif text-reading text-muted-foreground text-pretty">
        Reels, videos, posts, threads, pages and screenshots get understood, filed by topic and handed back here.
      </p>

      {/* a tiny Android share sheet */}
      <div className="relative mt-8 overflow-hidden rounded-[28px] bg-muted/70 px-5 pt-6 pb-0" aria-hidden>
        <div className={cn(CARD, "mx-auto max-w-[320px] rounded-b-none border-b-0 px-4 pt-2.5 pb-5 shadow-float")}>
          <div className="mx-auto mb-3 h-1 w-9 rounded-full bg-border" />
          <div className="flex items-center gap-2.5">
            <div className="size-9 flex-none rounded-lg bg-[color-mix(in_oklab,var(--t-orchid)_30%,var(--muted))]" />
            <div className="min-w-0 flex-1">
              <div className="h-2.5 w-4/5 rounded-full bg-foreground/15" />
              <div className="mt-1.5 h-2 w-2/5 rounded-full bg-foreground/10" />
            </div>
            <Share2 className="size-4 text-subtle-foreground" />
          </div>
          <div className="mt-4 grid grid-cols-4 gap-2">
            {APPS.map((a) => (
              <div key={a.name} className="flex flex-col items-center gap-1.5">
                {a.hue ? <span className={cn("size-11 rounded-full bg-(--tc)/25", a.hue)} />
                  : <span className="relative grid size-11 place-items-center">
                      <span className="absolute inset-[-5px] rounded-[18px] ring-2 ring-foreground/80 motion-safe:animate-tap" />
                      <Mark className="size-11 rounded-[13px]" />
                    </span>}
                <span className={cn("text-[11px] leading-none", a.hue ? "text-subtle-foreground" : "font-bold text-foreground")}>{a.name}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <ol className="mt-6 space-y-4">
        {[
          <>Open something worth keeping in Instagram, YouTube, X, Reddit or your browser.</>,
          <>Tap <b className="font-semibold text-foreground">Share</b>, then <b className="font-semibold text-foreground">Scrollback</b>.</>,
          <>Carry on scrolling. It's understood and filed by the time you're back.</>,
        ].map((s, i) => (
          <li key={i} className="flex gap-3.5">
            <span className="tabular grid size-7 flex-none place-items-center rounded-full bg-foreground text-[13px] font-bold text-background">{i + 1}</span>
            <span className="pt-0.5 text-[15px] leading-[22px] text-muted-foreground">{s}</span>
          </li>
        ))}
      </ol>

      <Link to="/welcome" className="mt-6 flex min-h-14 items-center gap-3 rounded-2xl border border-border px-4 py-3 press hover:bg-muted/40 active:bg-muted">
        <Smartphone className="size-5 flex-none text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">Set up this phone</span>
          <span className="block text-meta text-muted-foreground">So Scrollback shows up when you tap Share</span>
        </span>
        <ChevronRight className="size-4 text-muted-foreground" />
      </Link>

      <Button size="lg" className="mt-8 w-full" onClick={onAdd}><ClipboardPaste />Paste a link to start</Button>
      {onSample && (
        <Button size="lg" variant="ghost" className="mt-2 w-full" disabled={addingSample} onClick={onSample}>
          {addingSample ? "Adding samples…" : "Or explore with a sample library"}
        </Button>
      )}
      <p className="mt-3 flex items-center justify-center gap-1.5 text-meta text-muted-foreground">
        <ImagePlus className="size-4" />Screenshots, PDFs and podcasts work too
      </p>
    </section>
  );
}
