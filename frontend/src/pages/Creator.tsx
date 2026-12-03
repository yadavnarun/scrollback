import { useMemo, useReducer, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Check, RotateCw, Sparkles } from "lucide-react";
import { Markdown } from "@/components/Markdown";
import {
  at, CitationSheet, Dots, Empty, ErrorState, errorText, Glyph, IconButton, ItemRow, List, SectionLabel, SkeletonRows, Spinner, Thumb, toast,
  TopBar, useApi, usePaged,
} from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Citation, type CreatorDetail } from "@/lib/api";
import { clearRun, runPending, startRun } from "@/lib/browse";
import { langOf, savedCount } from "@/lib/item";
import { kindLabel } from "@/lib/share";
import { timeAgo } from "@/lib/util";
import { cn } from "@/lib/utils";

const fmt = (n: number | null | undefined) => (n == null ? "–" : Intl.NumberFormat("en", { notation: "compact" }).format(n));

export default function Creator() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const runKey = `creator-${id}`;
  const [, rerender] = useReducer((n: number) => n + 1, 0);
  // While an analysis is on its way, poll until its timestamp moves on.
  const c = useApi(["creator", id], () => api.creator(id), {
    refetchInterval: (q) => (q.state.data && runPending(runKey, q.state.data.analysis_at ?? null) ? 5000 : false),
  });
  const query = useMemo(() => ({ creator_id: id }), [id]);
  const feed = usePaged(query, `creator-${id}`);
  const [peek, setPeek] = useState<Citation | null>(null);
  const d = c.data;

  if (c.isPending) return <CreatorSkeleton />;
  if (!d) {
    return (
      <><TopBar back />
        <ErrorState error={c.error} onRetry={() => c.refetch()}
          notFound={{ title: "Creator not found", body: "They may have been merged with another handle or removed. Their saves are still in your library." }} />
      </>
    );
  }
  const analysing = runPending(runKey, d.analysis_at ?? null);
  const handle = at(d.handle, d.platform);
  const hasMetrics = d.top.some((t) => t.views != null || t.likes != null);

  async function follow() {
    const on = !d!.followed;
    qc.setQueryData<CreatorDetail>(["creator", id], (x) => x && { ...x, followed: on }); // optimistic
    try {
      const r = await api.followCreator(id, on);
      qc.setQueryData<CreatorDetail>(["creator", id], (x) => x && { ...x, followed: r.followed });
      qc.invalidateQueries({ queryKey: ["creators"] });
      toast(r.followed ? "Following" : "Unfollowed");
    } catch (e) {
      qc.setQueryData<CreatorDetail>(["creator", id], (x) => x && { ...x, followed: !on });
      toast(errorText(e) ?? "Couldn't change that");
    }
  }

  return (
    <>
      <TopBar back>
        {d.url && (
          <IconButton label={`Open on ${kindLabel(d.platform)}`} asChild>
            <a href={d.url} target="_blank" rel="noreferrer"><ArrowUpRight /></a>
          </IconButton>
        )}
      </TopBar>

      {/* Profile: glyph, handle, where they post, follow */}
      <header className="pt-2">
        <div className="flex items-center gap-4">
          <span className="relative flex-none">
            <span aria-hidden className={cn(`k-${d.platform}`, "grid size-16 place-items-center rounded-full bg-(--kh)/16 font-display text-[1.625rem] font-bold text-[color-mix(in_oklab,var(--kh)_60%,var(--foreground))] uppercase")}>
              {d.handle.replace(/^r\//, "").replace(/^@/, "").slice(0, 1)}
            </span>
            <Glyph kind={d.platform} round className="absolute -right-1 -bottom-1 size-7 bg-card shadow-card ring-2 ring-background [&_svg]:size-4" />
          </span>
          <div className="min-w-0 flex-1">
            <h1 className="truncate font-display text-title font-bold" lang={langOf(d.handle)}>{handle}</h1>
            <Dots className="mt-0.5">
              <span>{kindLabel(d.platform)}</span>
              {d.name && d.name !== d.handle && <span className="truncate">{d.name}</span>}
            </Dots>
          </div>
        </div>

        {/* Stats as a sentence, not a dashboard */}
        <p className="mt-5 font-serif text-[1.0625rem] leading-7 text-foreground/85 text-pretty">
          You've saved <b className="font-semibold text-foreground tabular">{d.count === 1 ? "one thing" : savedCount(d.count)}</b> from {handle}
          {d.avg_views != null
            ? d.count === 1
              ? <>, with <b className="font-semibold text-foreground tabular">{fmt(d.avg_views)} views</b>.</>
              : <>, and they average <b className="font-semibold text-foreground tabular">{fmt(d.avg_views)} views</b>.</>
            : "."}
        </p>

        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2">
          <Button variant={d.followed ? "secondary" : "default"} aria-pressed={d.followed} onClick={follow} className="min-w-[124px]">
            {d.followed ? <><Check />Following</> : "Follow"}
          </Button>
          <span className="min-w-0 flex-1 text-meta text-muted-foreground">
            {d.followed
              ? d.poll_error ? <span className="text-destructive">{d.poll_error}</span>
                : d.last_polled_at ? `Checked ${timeAgo(d.last_polled_at)} — new posts are saved for you.` : "New posts will be checked within a few hours."
              : "Follow to have their new posts saved automatically."}
          </span>
        </div>
      </header>

      {/* What works */}
      <section aria-labelledby="cr-works">
        <div className="mt-9 mb-3 flex items-baseline gap-2">
          <h2 id="cr-works" className="min-w-0 truncate font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">What works for {handle}</h2>
          {d.analysis_at && <span className="ml-auto flex-none text-meta font-medium text-subtle-foreground">{timeAgo(d.analysis_at)}</span>}
        </div>
        {d.analysis ? (
          <>
            <Markdown text={d.analysis} citations={d.analysis_citations} onCite={setPeek} />
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1">
              <Button size="sm" variant="ghost" className="-ml-3" disabled={analysing} aria-busy={analysing} onClick={() => analyse()}>
                {analysing ? <><Spinner className="size-4 border-current/30 border-t-current" />Analysing…</> : <><RotateCw />Refresh analysis</>}
              </Button>
              {analysing && <span role="status" className="text-meta text-muted-foreground">Usually under a minute.</span>}
            </div>
          </>
        ) : (
          <div className="rounded-2xl bg-muted px-4 py-4">
            <p className="font-serif text-[15.5px] leading-6 text-foreground/80">
              Their hooks, formats, length and what performs best — worked out from the {d.count === 1 ? "one save" : savedCount(d.count)} you've kept from them.
            </p>
            <Button variant="ink" size="sm" className="mt-3.5" disabled={d.count === 0 || analysing || (d as { can_analyse?: boolean }).can_analyse === false} aria-busy={analysing} onClick={() => analyse()}>
              {analysing ? <><Spinner className="size-4 border-current/30 border-t-current" />Analysing…</> : <><Sparkles />Analyse what works</>}
            </Button>
            {analysing && <p role="status" className="mt-2 text-meta text-muted-foreground">Usually under a minute. You can leave this page.</p>}
            {!analysing && (d as { can_analyse?: boolean; min_posts_to_analyse?: number }).can_analyse === false && (
              <p className="mt-2 text-meta text-muted-foreground">
                Save at least {(d as { min_posts_to_analyse?: number }).min_posts_to_analyse ?? 3} of their posts to spot patterns.
              </p>
            )}
          </div>
        )}
      </section>

      {hasMetrics && (
        <section aria-labelledby="cr-top">
          <SectionLabel><span id="cr-top">Top performers</span></SectionLabel>
          <List>
            <ol>
              {d.top.map((t, i) => (
                <li key={t.id}>
                  <Link to={`/reels/${t.id}`} className="relative flex gap-3.5 px-(--gutter) py-3.5 transition-colors duration-150 hover:bg-muted/40 active:bg-muted/70">
                    <span aria-hidden className="w-5 flex-none pt-0.5 text-right font-display text-[1.375rem] leading-7 font-bold text-subtle-foreground tabular">{i + 1}</span>
                    <Thumb r={{ thumb_url: t.thumb_url, thumb_aspect: "portrait", kind: t.kind, creator_handle: d.handle, url: null, source_title: t.title }} />
                    <span className="min-w-0 flex-1">
                      <span className="line-clamp-2 font-display text-[17px] leading-[22px] font-semibold tracking-[-0.014em] [&:lang(hi)]:font-sans" lang={langOf(t.title)}>{t.title || "Untitled"}</span>
                      {t.hook && <span className="mt-1 line-clamp-2 block font-serif text-[14.5px] leading-[21px] text-foreground/75 italic">“{t.hook}”</span>}
                      <Dots className="mt-1.5">
                        <span className="tabular font-semibold text-foreground/80">{fmt(t.views)} views</span>
                        {t.likes != null && <span className="tabular">{fmt(t.likes)} likes</span>}
                        {t.format && <span>{t.format}</span>}
                      </Dots>
                    </span>
                  </Link>
                </li>
              ))}
            </ol>
          </List>
        </section>
      )}

      <SectionLabel count={feed.total ?? undefined}>Everything you saved</SectionLabel>
      {feed.loading && !feed.items.length && <SkeletonRows n={2} />}
      {feed.error && !feed.items.length && <Empty title="Couldn't load their saves"><p>{feed.error}</p><Button variant="secondary" className="mt-4" onClick={feed.reload}>Try again</Button></Empty>}
      <List>{feed.items.map((r) => <ItemRow key={r.id} r={r} />)}</List>
      <div ref={feed.sentinel} />

      {peek && <CitationSheet c={peek} noun="Post" onClose={() => setPeek(null)} />}
    </>
  );

  async function analyse() {
    if (!d || runPending(runKey, d.analysis_at ?? null)) return;
    startRun(runKey, d.analysis_at ?? null);
    rerender();
    c.refetch(); // starts the polling interval
    try { await api.analyseCreator(id); toast("Analysing — this page updates when it's ready"); }
    catch (e) { clearRun(runKey); rerender(); toast(errorText(e) ?? "Couldn't start it"); }
  }
}

function CreatorSkeleton() {
  return (
    <>
      <TopBar back />
      <div aria-busy="true" aria-label="Loading" className="pt-2">
        <div className="flex items-center gap-4">
          <Skeleton className="size-16 rounded-full" />
          <div className="flex-1"><Skeleton className="h-7 w-3/5" /><Skeleton className="mt-2 h-3.5 w-1/4" /></div>
        </div>
        <Skeleton className="mt-6 h-4 w-11/12" /><Skeleton className="mt-2.5 h-4 w-2/3" />
        <Skeleton className="mt-5 h-11 w-32 rounded-xl" />
      </div>
    </>
  );
}
