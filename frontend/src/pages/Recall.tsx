import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { motion, useReducedMotion } from "motion/react";
import { AlertCircle, Check, ChevronLeft, ChevronRight, Flame, Play, Sparkles } from "lucide-react";
import { BottomBar, ErrorState, IconButton, Kbd, Thumb, toast, useBack } from "../components/kit";
import { Button } from "../components/ui/button";
import { Skeleton } from "../components/ui/skeleton";
import {
  fmtInterval, GRADE_LABEL, GRADES, GradeQueue, inWords, keepCompounds, nextIntervalFor, pendingGrades, recallApi, streakAfter, streakLabel, type DueCard, type Grade, type RecallToday,
} from "../lib/recall";
import { cn } from "../lib/utils";
import { buzz, fmtTime } from "../lib/ux";
import { SwipeCard, type Enter, type SwipeHandle } from "./recall/SwipeCard";
import { ServerName } from "../lib/deployment";

const deva = (s: string | null | undefined) => (s && /[ऀ-ॿ]/.test(s) ? "hi" : undefined);
type Done = { card: DueCard; grade: Grade; days: number };
type Unsaved = { card: DueCard; grade: Grade };
const KIND_LABEL: Record<string, string> = { principle: "Principle", tactic: "Tactic", fact: "Fact" };
const EASE = [0.22, 1, 0.36, 1] as const;

/** Grade buttons: Got it = marker (remembered), Fuzzy = sky, Forgot = tinted destructive. */
const GRADE_BTN: Record<Grade, string> = {
  forgot: "bg-destructive/10 text-destructive",
  fuzzy: "tc-sky bg-(--tc)/15 text-(--tc-ink)",
  good: "bg-marker text-marker-foreground",
};
const GRADE_DOT: Record<Grade, string> = { forgot: "bg-destructive", fuzzy: "tc-sky bg-(--tc)", good: "bg-marker" };
const KEYS: Record<string, Grade> = { "1": "forgot", "2": "fuzzy", "3": "good", ArrowLeft: "forgot", ArrowUp: "fuzzy", ArrowRight: "good" };

export default function Recall() {
  const nav = useNavigate();
  const back = useBack();
  // A one-off fetch per visit: never refetched behind the session (that would reshuffle the deck mid-way).
  const today = useQuery({
    queryKey: ["recall-today"], queryFn: () => recallApi.today(),
    staleTime: Infinity, gcTime: 0, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  const cards = today.data?.cards ?? [];
  const [i, setI] = useState(0);
  const [shown, setShown] = useState(false);
  const [done, setDone] = useState<Done[]>([]);
  const [armed, setArmed] = useState<Grade | null>(null);
  const [enter, setEnter] = useState<Enter>("fresh");
  const card = useRef<SwipeHandle>(null);

  // Grades that didn't reach the Mac: kept here, shown on the finish screen, retried on demand and when back online.
  const [unsaved, setUnsaved] = useState<Unsaved[]>([]);
  const [retrying, setRetrying] = useState(false);
  const unsavedRef = useRef(unsaved);
  unsavedRef.current = unsaved;
  const retryBusy = useRef(false);
  const retry = useRef<() => Promise<void>>(async () => {});
  retry.current = async () => {
    const list = unsavedRef.current;
    if (!list.length || retryBusy.current) return;
    retryBusy.current = true; setRetrying(true);
    // With when each was answered, so one that did land (only its reply was lost) comes back as a duplicate.
    const answered = new Map(pendingGrades.list().map((p) => [p.id, p.at]));
    const res = await Promise.allSettled(list.map((u) => recallApi.grade(u.card.id, u.grade, answered.get(u.card.id))));
    const saved = new Set(list.filter((_, n) => res[n].status === "fulfilled"));
    const ids = new Set([...saved].map((u) => u.card.id));
    pendingGrades.list().filter((p) => ids.has(p.id)).forEach((p) => pendingGrades.remove(p));
    setUnsaved((cur) => cur.filter((u) => !saved.has(u)));
    retryBusy.current = false; setRetrying(false);
    const left = list.length - saved.size;
    toast.dismiss("recall-fail"); // an updated sonner toast would keep the old "Retry" action
    if (!left) toast(list.length === 1 ? "Grade saved" : `${list.length} grades saved`);
    else toast(`${left} ${left === 1 ? "grade" : "grades"} still not saved`, {
      id: "recall-fail", description: `${ServerName()} may be asleep. They'll go when it's back.`,
      action: { label: "Retry", onClick: () => retry.current() },
    });
  };
  const fail = useRef<(c: DueCard, g: Grade) => void>(() => {});
  fail.current = (c, g) => {
    setUnsaved((cur) => [...cur.filter((u) => u.card.id !== c.id), { card: c, grade: g }]);
    toast("Couldn't save that grade", { id: "recall-fail", action: { label: "Retry", onClick: () => retry.current() } });
  };
  const queue = useMemo(() => new GradeQueue<DueCard>((c, g, at) => recallApi.grade(c.id, g, at), (c, g) => fail.current(c, g), 4000, undefined,
    { add: (c, grade, at) => pendingGrades.add({ id: c.id, grade, at }), remove: (c, at) => pendingGrades.remove({ id: c.id, at }) }), []);
  useEffect(() => {
    const on = () => retry.current();
    addEventListener("online", on);
    return () => removeEventListener("online", on);
  }, []);

  // Leaving the page (or the app) sends whatever is still waiting out its undo window.
  useEffect(() => {
    const out = () => queue.flush();
    addEventListener("pagehide", out);
    const vis = () => document.visibilityState === "hidden" && queue.flush();
    document.addEventListener("visibilitychange", vis);
    return () => { removeEventListener("pagehide", out); document.removeEventListener("visibilitychange", vis); out(); };
  }, [queue]);

  const c = cards[i];
  const finished = !today.isPending && i >= cards.length;

  const undo = useRef<() => void>(() => {});
  undo.current = () => {
    const back = queue.undo();
    if (!back) return;
    buzz(6);
    toast.dismiss("recall-grade");
    setEnter(back.grade);
    setDone((d) => d.slice(0, -1));
    setI((n) => Math.max(0, n - 1));
    setShown(true);
  };

  const commit = useCallback((g: Grade) => {
    if (!c) return;
    const days = nextIntervalFor(g, c);
    queue.push(c, g);
    setDone((d) => [...d, { card: c, grade: g, days }]);
    setShown(false);
    setEnter("deck");
    setI((n) => n + 1);
    if (i + 1 >= cards.length) buzz([10, 60, 10, 60, 24]);
    toast(`${GRADE_LABEL[g]} · back ${inWords(days)}`, {
      id: "recall-grade", duration: 4000, action: { label: "Undo", onClick: () => undo.current() },
    });
  }, [c, queue, i, cards.length]);

  const reveal = useCallback(() => { buzz(6); setShown(true); }, []);

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as Element)?.closest?.("input, textarea")) return;
      if ((e.key === "z" || e.key === "Z") && (e.metaKey || e.ctrlKey) && !e.altKey) { e.preventDefault(); undo.current(); return; }
      if (!c || e.metaKey || e.ctrlKey || e.altKey) return;
      if (!shown && (e.key === " " || e.key === "Enter")) { e.preventDefault(); reveal(); return; }
      if (!shown) return;
      const g = KEYS[e.key];
      if (g) { e.preventDefault(); card.current?.fling(g); }
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [c, shown, reveal]);

  if (today.isPending) return <Shell onBack={back}><LoadingCard /></Shell>;
  if (today.error && !cards.length) {
    return <Shell onBack={back}><ErrorState error={today.error} onRetry={() => today.refetch()} /></Shell>;
  }

  if (finished) {
    return (
      <Shell onBack={back} heading={false}>
        <Finish graded={done} data={today.data ?? null} unsaved={unsaved} retrying={retrying} onRetry={() => retry.current()}
          onDone={() => { queue.flush(); nav("/"); }} />
      </Shell>
    );
  }

  const next = cards[i + 1];
  return (
    <Shell onBack={back} count={`${i + 1} of ${cards.length}`} canUndo={done.length > 0}>
      <div className="mb-4 flex gap-1" role="progressbar" aria-label="Recall progress" aria-valuemin={0} aria-valuemax={cards.length} aria-valuenow={i}>
        {cards.map((_, n) => (
          <span key={n} className="relative h-1 flex-1 overflow-hidden rounded-full bg-border">
            <i className={cn("absolute inset-0 origin-left rounded-full bg-primary transition-transform duration-300 ease-out-quint",
              n < i ? "scale-x-100" : n === i ? (shown ? "scale-x-50" : "scale-x-[0.12]") : "scale-x-0")} />
          </span>
        ))}
      </div>

      {/* the deck: the next card waits underneath, slightly smaller */}
      <div className="relative min-h-[min(64dvh,600px)] mb-4 flex-1 [@media(min-width:768px)_and_(min-height:900px)]:mt-auto md:max-h-[560px] md:min-h-[min(64dvh,520px)] [@media(max-height:520px)]:min-h-[max(56dvh,200px)]">
        {next && (
          <div aria-hidden key={`peek-${next.id}`}
            className="absolute inset-0 translate-y-3.5 scale-[0.95] rounded-[28px] border border-border bg-card opacity-60 shadow-card dark:border-transparent">
            <div className="px-6 pt-6"><From c={next} /></div>
          </div>
        )}
        <SwipeCard key={c.id} ref={card} revealed={shown} onReveal={reveal} onCommit={commit} onArm={setArmed} enter={enter}
          label={shown ? `${c.question} — answer shown. Swipe right for got it, left for forgot, up for fuzzy` : `${c.question} — show the answer`}>
          <CardFace c={c} shown={shown} />
        </SwipeCard>
      </div>

      <BottomBar className="-mx-(--gutter) mt-auto [@media(min-width:768px)_and_(min-height:900px)]:mt-0 [@media(min-width:768px)_and_(min-height:900px)]:mb-auto bg-gradient-to-b from-transparent to-background to-25% px-(--gutter) pt-2 pb-[max(16px,env(safe-area-inset-bottom))]">
        {!shown ? (
          <Button size="lg" className="h-14 w-full [@media(max-height:520px)]:h-12" onClick={reveal}>
            Show answer<Kbd hint className={KBD_ON_BUTTON + " bg-black/25 text-white"}>Space</Kbd>
          </Button>
        ) : (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.22, ease: EASE }}>
            <div className="grid grid-cols-3 gap-2">
              {GRADES.map((g, n) => (
                <button key={g} type="button" onClick={() => card.current?.fling(g)}
                  className={cn("relative flex h-[60px] flex-col items-center justify-center gap-0.5 rounded-2xl font-semibold press [@media(max-height:520px)]:h-12",
                    "transition-[transform,box-shadow] duration-150 ease-out-quint", GRADE_BTN[g],
                    armed === g && "scale-[1.04] shadow-[0_0_0_2px_var(--background),0_0_0_4px_currentColor]")}>
                  <span className="inline-flex items-center gap-1 text-[15px]">{g === "good" && <Check className="size-4" strokeWidth={2.5} />}{GRADE_LABEL[g]}</span>
                  <span className="tabular text-meta font-medium opacity-75">{fmtInterval(nextIntervalFor(g, c))}</span>
                  <Kbd hint className={KBD_ON_BUTTON + " absolute top-1.5 right-1.5 m-0 bg-current/10 text-inherit"}>{n + 1}</Kbd>
                </button>
              ))}
            </div>
            <p aria-hidden className="mt-2.5 text-center text-meta font-medium text-subtle-foreground [@media(max-height:520px)]:hidden">
              or swipe <span className="text-muted-foreground">← forgot</span> · <span className="text-muted-foreground">↑ fuzzy</span> · <span className="text-muted-foreground">got it →</span>
            </p>
          </motion.div>
        )}
      </BottomBar>
    </Shell>
  );
}

/** The kit's key cap, flattened to sit inside a filled button. */
const KBD_ON_BUTTON = "h-4 min-w-5 border-0 px-1.5 text-[11px] leading-4";

function Shell({ onBack, count, canUndo, heading = true, children }: { onBack: () => void; count?: string; canUndo?: boolean; heading?: boolean; children: React.ReactNode }) {
  return (
    <div className="mx-auto -mb-8 flex min-h-dvh w-full max-w-[560px] flex-col">
      {heading && <h1 className="sr-only">Recall</h1>}
      <header className="-mx-2 flex min-h-14 items-center gap-1 pt-[env(safe-area-inset-top)] [@media(max-height:520px)]:min-h-11">
        <IconButton label="Back" className="text-foreground" onClick={onBack}><ChevronLeft className="size-6" strokeWidth={2} /></IconButton>
        <span className="eyebrow tabular">{count ?? "Recall"}</span>
        <span className="flex-1" />
        {canUndo && <span className="mr-2 hidden text-meta font-medium text-subtle-foreground [@media(hover:hover)_and_(pointer:fine)]:inline">⌘Z to undo</span>}
      </header>
      {children}
    </div>
  );
}

function From({ c }: { c: DueCard }) {
  return (
    <div className="flex min-h-7 items-center gap-2.5">
      <Thumb className="size-7 rounded-[7px] before:hidden [&_.glyph]:hidden [&_.spec]:hidden [&.tile]:grid [&.tile]:place-items-center [&.tile]:p-0 [&.tile_.glyph]:m-0 [&.tile_.glyph]:grid"
        r={{ thumb_url: c.thumb_url, thumb_aspect: "portrait", kind: c.kind, creator_handle: null, url: null, source_title: c.reel_title }} />
      <span className="eyebrow flex-none">From</span>
      <span className="min-w-0 truncate text-meta font-semibold text-muted-foreground" lang={deva(c.reel_title)}>{c.reel_title || "a save"}</span>
      {c.insight_kind && KIND_LABEL[c.insight_kind] && (
        <span className="ml-auto flex-none rounded-full bg-muted px-2 py-0.5 text-[11px] font-semibold text-muted-foreground">{KIND_LABEL[c.insight_kind]}</span>
      )}
    </div>
  );
}

function CardFace({ c, shown }: { c: DueCard; shown: boolean }) {
  const reduce = useReducedMotion();
  return (
    <div className="flex min-h-0 flex-1 flex-col px-6 pt-6 pb-6 [@media(max-height:520px)]:px-5 [@media(max-height:520px)]:pt-4 [@media(max-height:520px)]:pb-3">
      <From c={c} />
      <div className="flex min-h-0 flex-1 flex-col justify-center-safe overflow-y-auto overscroll-contain touch-none py-6 [@media(max-height:520px)]:touch-pan-y [@media(max-height:520px)]:py-3">
        <motion.h2 layout={!reduce ? "position" : false} transition={{ duration: 0.3, ease: EASE }}
          className="font-serif text-[26px] leading-[34px] font-medium tracking-[-0.012em] text-pretty text-foreground md:text-[28px] md:leading-[37px] [&:lang(hi)]:leading-[42px] [@media(max-height:520px)]:text-[21px] [@media(max-height:520px)]:leading-[28px]"
          lang={deva(c.question)}>{keepCompounds(c.question)}</motion.h2>
        {shown && (
          <motion.div initial={reduce ? false : { opacity: 0, y: 10, clipPath: "inset(0 0 100% 0)" }} animate={{ opacity: 1, y: 0, clipPath: "inset(0 0 0% 0)" }}
            transition={{ duration: 0.32, ease: EASE }} className="mt-5 border-t border-border pt-5">
            <p className="font-serif text-[19px] leading-[30px] text-foreground [&:lang(hi)]:leading-[34px]" lang={deva(c.answer)}>{keepCompounds(c.answer)}</p>
            {c.insight && c.insight.trim() !== c.answer.trim() && (
              <p className="mt-3 font-serif text-[15.5px] leading-6 text-muted-foreground" lang={deva(c.insight)}>{c.insight}</p>
            )}
            <div className="-mb-2 mt-3 flex flex-wrap gap-x-5">
              {c.at_s != null && c.has_video && (
                <Link to={`/reels/${c.reel_id}?t=${Math.floor(c.at_s)}`} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-foreground press">
                  <Play className="size-4" />Watch the moment <span className="tabular text-subtle-foreground">{fmtTime(c.at_s)}</span>
                </Link>
              )}
              <Link to={`/reels/${c.reel_id}`} className="inline-flex min-h-11 items-center gap-0.5 text-sm font-semibold text-muted-foreground press hover:text-foreground">
                Open the source<ChevronRight className="size-4" />
              </Link>
            </div>
          </motion.div>
        )}
      </div>
    </div>
  );
}

function LoadingCard() {
  return (
    <>
      <div className="mb-4 flex gap-1">{[0, 1, 2, 3, 4].map((n) => <Skeleton key={n} className="h-1 flex-1 rounded-full" />)}</div>
      <div aria-busy="true" aria-label="Loading" className="flex min-h-[min(64dvh,600px)] flex-1 flex-col rounded-[28px] border border-border bg-card p-6 shadow-card dark:border-transparent">
        <div className="flex items-center gap-2.5"><Skeleton className="size-7 rounded-[7px]" /><Skeleton className="h-3 w-2/5" /></div>
        <div className="flex flex-1 flex-col justify-center gap-3">
          <Skeleton className="h-6 w-[92%]" /><Skeleton className="h-6 w-3/4" /><Skeleton className="h-6 w-1/2" />
        </div>
      </div>
      <Skeleton className="mt-4 h-14 w-full rounded-2xl" />
    </>
  );
}

/** Days in a row with Recall done, on the finish screen. */
function StreakChip({ label, className }: { label: string; className?: string }) {
  return (
    <span className={cn("inline-flex h-8 items-center gap-1.5 rounded-full bg-marker/35 px-3 text-[13.5px] font-semibold text-marker-ink", className)}>
      <Flame className="size-[15px]" strokeWidth={2.25} />{label}
    </span>
  );
}

function Finish({ graded, data, unsaved, retrying, onRetry, onDone }: {
  graded: Done[]; data: RecallToday | null; unsaved: Unsaved[]; retrying: boolean; onRetry: () => void; onDone: () => void;
}) {
  const reduce = useReducedMotion();
  const before = data?.reviewed_today ?? 0;
  const counts = { good: 0, fuzzy: 0, forgot: 0 } as Record<Grade, number>;
  graded.forEach((g) => counts[g.grade]++);
  const soonest = graded.length ? Math.min(...graded.map((g) => g.days)) : null;
  const serverNext = data?.next_due_at ? new Date(data.next_due_at) : null;
  const dayDiff = (d: Date) => {
    const a = new Date(); a.setHours(0, 0, 0, 0);
    const b = new Date(d); b.setHours(0, 0, 0, 0);
    return Math.round((b.getTime() - a.getTime()) / 86400000);
  };
  const candidates = [soonest, serverNext ? dayDiff(serverNext) : null].filter((x): x is number => x != null);
  const nextDays = candidates.length ? Math.max(1, Math.min(...candidates)) : null;
  const next = nextDays == null ? null : nextDays === 1 ? "Next recall tomorrow." : `Next recall ${inWords(nextDays)}.`;
  const rise = (n: number) => (reduce ? {} : {
    initial: { opacity: 0, y: 10 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.42, ease: EASE, delay: 0.08 + n * 0.05 },
  });
  const notSaved = new Set(unsaved.map((u) => u.card.id));
  const streak = streakLabel(streakAfter(data?.streak, graded.length - unsaved.length));

  const doneBtn = (
    <BottomBar className="mt-auto bg-gradient-to-b from-transparent to-background to-25% pt-8 pb-[max(16px,env(safe-area-inset-bottom))]">
      <Button size="lg" className="w-full" onClick={onDone}>Done</Button>
    </BottomBar>
  );

  if (!graded.length) {
    return (
      <div className="flex flex-1 flex-col">
        <motion.div {...rise(0)} className="flex flex-1 flex-col items-center justify-center pb-10 text-center">
          <div className="mb-5 grid size-16 place-items-center rounded-[20px] bg-muted text-muted-foreground"><Sparkles className="size-7" strokeWidth={1.75} /></div>
          <h1 className="font-display text-title font-semibold text-balance">{before ? "Done for today" : "Nothing to recall today"}</h1>
          <p className="mt-2 max-w-[34ch] font-serif text-reading text-muted-foreground text-pretty">
            {before ? `You went through ${before} ${before === 1 ? "card" : "cards"} earlier. Things you remember get spaced further apart.`
              : "New saves add their key points here. Star any point on a save to add it."}
          </p>
          {next && <p className="mt-3 text-meta font-semibold text-muted-foreground">{next}</p>}
          {before > 0 && streak && <StreakChip label={streak} className="mt-4" />}
        </motion.div>
        {doneBtn}
      </div>
    );
  }

  // The marker is for what you remembered: it only lights up for "got it".
  const n = graded.length;
  const cardsWord = n === 1 ? "card" : "cards";
  const heading = counts.good === n ? <><span className="tabular">{n}</span> {cardsWord} <span className="marker">remembered</span></>
    : counts.good > 0 ? <><span className="tabular">{counts.good}</span> of <span className="tabular">{n}</span> <span className="marker">remembered</span></>
    : <><span className="tabular">{n}</span> {cardsWord} reviewed</>;
  // "forgot" always comes back tomorrow, so don't say "tomorrow" twice.
  const body = counts.forgot ? "The ones you forgot come back tomorrow — that's how they stick."
    : <>Each one now waits longer before it comes back.{next && <> {next}</>}</>;
  const tally = (["good", "fuzzy", "forgot"] as Grade[]).filter((g) => counts[g]);
  return (
    <div className="flex flex-1 flex-col pt-6">
      <motion.div {...(reduce ? {} : { initial: { scale: 0.6, opacity: 0, rotate: -8 }, animate: { scale: 1, opacity: 1, rotate: -4 }, transition: { duration: 0.42, ease: EASE } })}
        className={cn("mb-6 grid size-16 place-items-center rounded-[20px]", counts.good ? "bg-marker text-marker-foreground shadow-card" : "bg-muted text-foreground")}>
        <svg viewBox="0 0 24 24" className="size-8" fill="none" stroke="currentColor" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <motion.path d="M5 12.5l4.5 4.5L19 7.5" initial={reduce ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.36, delay: 0.22, ease: EASE }} />
        </svg>
      </motion.div>
      <motion.div {...rise(1)}>
        <div className="eyebrow mb-1">Today's recall</div>
        <h1 className="font-display text-display font-bold text-balance">{heading}</h1>
      </motion.div>
      <motion.div {...rise(2)} className="mt-4 flex flex-wrap gap-2">
        {streak && <StreakChip label={streak} />}
        {tally.map((g) => (
          <span key={g} className="inline-flex h-8 items-center gap-2 rounded-full bg-muted px-3 text-[13.5px] font-semibold text-foreground/80">
            <i className={cn("size-2 rounded-[3px]", GRADE_DOT[g])} /><span className="tabular">{counts[g]}</span> {GRADE_LABEL[g].toLowerCase()}
          </span>
        ))}
      </motion.div>
      <motion.p {...rise(3)} className="mt-4 font-serif text-reading text-muted-foreground text-pretty">{body}</motion.p>

      {unsaved.length > 0 && (
        <div role="status" className="mt-5 flex items-center gap-3 rounded-2xl bg-destructive/10 py-2.5 pr-2.5 pl-3.5">
          <AlertCircle className="size-[18px] flex-none text-destructive" />
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-destructive">
              <span className="tabular">{unsaved.length}</span> {unsaved.length === 1 ? "grade" : "grades"} didn't save
            </div>
            <div className="text-meta text-muted-foreground">Those cards will come back as if unseen. {ServerName()} may be asleep.</div>
          </div>
          <Button variant="ink" size="sm" className="flex-none" disabled={retrying} onClick={onRetry}>{retrying ? "Saving…" : "Retry"}</Button>
        </div>
      )}

      <ol className="-mx-(--gutter) mt-6">
        {graded.map((g, k) => (
          <motion.li key={g.card.id} {...rise(4 + k)}>
            <Link to={`/reels/${g.card.reel_id}`}
              className="relative flex items-baseline gap-3 px-(--gutter) py-3 hover:bg-muted/40 active:bg-muted/70 [li+li_&]:before:absolute [li+li_&]:before:inset-x-(--gutter) [li+li_&]:before:top-0 [li+li_&]:before:border-t [li+li_&]:before:border-border [li+li_&]:before:content-['']">
              <i aria-label={GRADE_LABEL[g.grade]} role="img" className={cn("size-2 flex-none -translate-y-px rounded-[3px]", GRADE_DOT[g.grade])} />
              <span className="line-clamp-2 flex-1 font-serif text-[15.5px] leading-[22px] text-foreground/85" lang={deva(g.card.question)}>{keepCompounds(g.card.question)}</span>
              {notSaved.has(g.card.id)
                ? <span className="flex-none text-meta font-semibold text-destructive">Not saved</span>
                : <span className="tabular flex-none text-meta font-semibold text-subtle-foreground" title={`Back ${inWords(g.days)}`}>{fmtInterval(g.days)}</span>}
            </Link>
          </motion.li>
        ))}
      </ol>
      {doneBtn}
    </div>
  );
}
