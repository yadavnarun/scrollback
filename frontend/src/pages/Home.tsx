import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Settings, X } from "lucide-react";
import { AddSheet } from "../components/AddSheet";
import { ModelProgress, useModelStatus } from "../components/getting-ready";
import { SampleNote, useAddSample } from "../components/sample";
import { ScopeEmpty, ScopeSwitcher, useScopeLabel } from "../components/vaults";
import { useScope } from "../lib/scope";
import { ErrorState, Fab, Health, IconButton, Mark, PageHeader, SkeletonRows, toast, useHealth, usePaged } from "../components/kit";
import { req, type PracticeT } from "../lib/api";
import { dateOverline, digestIsFresh, editionDek } from "../lib/today";
import { cn } from "../lib/utils";
import { buzz, groupByDay } from "../lib/ux";
import { useOutbox } from "../state/outbox";
import { useOnVisible, usePullToRefresh, useToday } from "./home/hooks";
import {
  Connection, Feed, FirstRun, FromPast, JustUnderstood, LeadSkeleton, NeedsAttention, Practice, RecallCard, WeekTeaser,
} from "./home/sections";
import { SEEN_DIGEST } from "./home/week";

type PracticeStatus = "done" | "dropped" | "later";
const PRACTICE_UNDO_MS = 5000;
const PRACTICE_TOAST: Record<PracticeStatus, string> = {
  done: "Nice — marked as used", later: "Moved to next week", dropped: "Dropped from this week",
};

export default function Home() {
  const outbox = useOutbox();
  const health = useHealth(outbox.count);
  const today = useToday();
  const models = useModelStatus();
  const scope = useScope();
  const { label: scopeLabel } = useScopeLabel();
  const query = useMemo(() => ({}), []);
  const feed = usePaged(query, "home");
  const [adding, setAdding] = useState(false);
  const [fabHidden, setFabHidden] = useState(false);
  // Rise the sections in only on a cold load, not when coming back to a cached screen.
  const [entering] = useState(() => !feed.items.length && !today.data);

  const refreshAll = useCallback(() => Promise.all([today.refresh(), feed.refreshFirst()]), [today.refresh, feed.refreshFirst]); // eslint-disable-line react-hooks/exhaustive-deps
  const sample = useAddSample(refreshAll);
  const ptr = usePullToRefresh(refreshAll);
  useOnVisible(refreshAll);

  // Keep processing items fresh without hammering the server.
  const busy = feed.items.some((r) => r.status === "queued" || r.status === "processing");
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => { if (document.visibilityState === "visible") refreshAll(); }, 5000);
    return () => clearInterval(t);
  }, [busy, refreshAll]);

  useEffect(() => {
    let last = scrollY;
    const on = () => { setFabHidden(scrollY > last && scrollY > 200); last = scrollY; };
    addEventListener("scroll", on, { passive: true });
    return () => removeEventListener("scroll", on);
  }, []);

  // "Used it / Later / Drop": the card goes at once with an Undo toast; the server hears about it once the toast
  // has gone (or when you leave), the same undo window as Recall's grades. There is no server-side undo for "later".
  const [practiceOverride, setPracticeOverride] = useState<Record<number, PracticeStatus>>({});
  const pendingPractice = useRef(new Map<number, { status: PracticeStatus; timer: number }>());
  const forget = (id: number) => setPracticeOverride(({ [id]: _, ...rest }) => rest);
  const sendPractice = useCallback((id: number, status: PracticeStatus) => {
    req<PracticeT>(`/api/practice/${id}`, { method: "POST", body: JSON.stringify({ status }), keepalive: true })
      .then(() => today.refresh())
      .then(() => forget(id))
      .catch(() => {
        forget(id);
        toast("Couldn't save that", { action: { label: "Retry", onClick: () => setPractice.current(id, status) } });
      });
  }, [today.refresh]); // eslint-disable-line react-hooks/exhaustive-deps
  const flushPractice = useCallback((id?: number) => {
    for (const [pid, p] of [...pendingPractice.current]) {
      if (id != null && pid !== id) continue;
      clearTimeout(p.timer);
      pendingPractice.current.delete(pid);
      sendPractice(pid, p.status);
    }
  }, [sendPractice]);
  const setPractice = useRef<(id: number, status: PracticeStatus) => void>(() => {});
  setPractice.current = (id, status) => {
    flushPractice(); // one undo at a time
    buzz(status === "done" ? [8, 40, 12] : 6);
    setPracticeOverride((o) => ({ ...o, [id]: status }));
    pendingPractice.current.set(id, { status, timer: window.setTimeout(() => flushPractice(id), PRACTICE_UNDO_MS) });
    toast(PRACTICE_TOAST[status], {
      id: "practice", duration: PRACTICE_UNDO_MS,
      action: {
        label: "Undo", onClick: () => {
          const p = pendingPractice.current.get(id);
          if (!p) return;
          clearTimeout(p.timer);
          pendingPractice.current.delete(id);
          forget(id);
          buzz(6);
        },
      },
    });
  };
  useEffect(() => {
    const out = () => flushPractice();
    addEventListener("pagehide", out);
    return () => { removeEventListener("pagehide", out); out(); };
  }, [flushPractice]);

  const seen = (() => { try { return localStorage.getItem(SEEN_DIGEST); } catch { return null; } })();
  const d = today.data;
  const practice = d ? d.practice.flatMap((p) => {
    const o = practiceOverride[p.id];
    return !o ? [p] : o === "done" ? [{ ...p, status: "done" as const }] : [];
  }) : [];
  const groups = groupByDay(feed.items);
  const emptyLibrary = !feed.loading && feed.total === 0;
  const rise = (i: number, className?: string) =>
    ({ className: cn(entering && "animate-rise", className), style: entering ? { animationDelay: `${i * 40}ms` } : undefined });

  return (
    <div className="relative">
      {/* pull-to-refresh puck (moved by usePullToRefresh) */}
      <div ref={ptr.ind} aria-hidden={!ptr.refreshing} role="status" aria-label={ptr.refreshing ? "Refreshing" : undefined}
        className="group pointer-events-none fixed top-[calc(8px+env(safe-area-inset-top))] left-1/2 z-[7] xl:left-stage-center grid size-[38px] place-items-center rounded-full bg-card opacity-0 shadow-float [transform:translate(-50%,-52px)]">
        <i className={cn("size-[18px] rounded-full border-2 border-border border-t-muted-foreground transition-colors group-[.armed]:border-t-primary group-[.armed]:border-r-primary",
          ptr.refreshing && "animate-spin border-t-primary border-r-primary")} />
      </div>

      <PageHeader className="pb-0" title="Today"
        eyebrow={<span className="inline-flex items-center gap-2"><Mark className="size-4 rounded-[4px] xl:hidden" />{dateOverline()}</span>}>
        <ScopeSwitcher className="mr-1" />
        {/* the desktop rail has Settings already */}
        <IconButton label="Settings" className="xl:hidden" asChild><Link to="/settings"><Settings /></Link></IconButton>
      </PageHeader>
      {d && !emptyLibrary
        ? <p className="mt-1.5 max-w-[34ch] font-serif text-[17px] leading-[25px] text-muted-foreground text-pretty animate-rise">{editionDek(d)}</p>
        : <div className="h-[25px]" />}

      {(health || outbox.dropped) && (
        <div className="mt-4 flex flex-col items-start gap-2">
          <Health h={health} />
          {outbox.dropped && (
            <button type="button" onClick={outbox.clearDropped}
              className="flex min-h-11 w-full items-center gap-2.5 rounded-xl bg-destructive/10 px-3.5 text-left text-sm font-semibold text-destructive press">
              <span className="flex-1">{outbox.dropped}</span><X className="size-4" aria-label="Dismiss" />
            </button>
          )}
        </div>
      )}

      <ModelProgress status={models} className="mt-4"
        note="Only on the first run. Saves wait for the models, then carry on by themselves." />
      {feed.items.some((r) => r.sample) && <SampleNote className="mt-4" />}

      {!emptyLibrary && (
        <div {...rise(0, "mt-6")}>
          {d ? <RecallCard recall={d.recall} /> : today.loading ? <LeadSkeleton /> : null}
          {d?.digest && digestIsFresh(d.digest, seen) && <WeekTeaser digest={d.digest} />}
          {!!d?.failed && <NeedsAttention n={d.failed} />}
        </div>
      )}

      {d && !emptyLibrary && <>
        <div {...rise(1)}><JustUnderstood items={d.just_understood} /></div>
        <div {...rise(2)}><Practice list={practice} onPractice={(id, st) => setPractice.current(id, st)} /></div>
        {d.connection && <div {...rise(3)}><Connection c={d.connection} /></div>}
        <FromPast items={d.past} />
      </>}

      {feed.loading && !feed.items.length && <div className="mt-9"><SkeletonRows /></div>}
      {feed.error && !feed.items.length && (
        <ErrorState error={today.rawError ?? new Error(feed.error)} title={today.rawError ? undefined : "Can't load your library"}
          onRetry={() => { feed.reload(); today.refresh(); }} />
      )}
      {emptyLibrary && (scope === "all" ? <FirstRun onAdd={() => setAdding(true)} onSample={sample.add} addingSample={sample.busy} /> : <ScopeEmpty onAdd={() => setAdding(true)} />)}

      <Feed groups={groups} done={feed.done} total={feed.total} onChanged={feed.reload}
        title={scope === "all" ? undefined : scope === "personal" ? "Only yours" : `Everything in ${scopeLabel}`} />
      <div ref={feed.sentinel} />
      {feed.loading && feed.items.length > 0 && <SkeletonRows n={2} />}

      <Fab hidden={fabHidden || emptyLibrary} onClick={() => setAdding(true)} />
      {adding && <AddSheet onClose={() => { setAdding(false); feed.reload(); today.refresh(); }} />}
    </div>
  );
}
