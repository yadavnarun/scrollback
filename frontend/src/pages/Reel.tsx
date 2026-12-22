import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, PencilLine } from "lucide-react";
import {
  at, chipVariants, confirmDialog, Dots, ErrorState, errorText, Icon, IconButton, isNotFound, NotFound, SectionLabel, TagChips, toast, TopBar, topicHue, useApi,
} from "../components/kit";
import { Skeleton } from "../components/ui/skeleton";
import { api, type InsightT, type ReelDetail } from "../lib/api";
import { entitiesOf, fmtDuration, langOf, originName, placeholderTitle, seedCard, updatePoint, type ItemDetail } from "../lib/item";
import { kindLabel } from "../lib/share";
import { itemNotes, shareText } from "../lib/export";
import { timeAgo } from "../lib/util";
import { cn } from "../lib/utils";
import { buzz, smooth } from "../lib/ux";
import { CollectionPicker } from "../components/CollectionPicker";
import { Connected } from "./item/Connected";
import { Deeper } from "./item/Deeper";
import { AudioPlayer, DocumentFacts, Outline } from "./item/Document";
import { Hero, hasMedia, Masthead, sourceHost, type Seek } from "./item/Hero";
import { HowMade, type Craft } from "./item/HowMade";
import { audienceOf, InComments } from "./item/InComments";
import { KeyPoints } from "./item/KeyPoints";
import { ItemMenu, menuIcons, type MenuAction } from "./item/Menu";
import { NoteField } from "./item/Note";
import { SourceDrawer } from "./item/SourceDrawer";
import { Failed, Partial, Processing, QuickImported } from "./item/Status";
import { importsApi } from "../lib/imports";
import { SampleNote } from "../components/sample";
import { TopicPicker } from "./item/TopicPicker";
import { InVaults } from "./item/Vaults";
import { useMe } from "../components/vaults";
import { hasShared, listNames, vaultName } from "../lib/vaults";
import { track, useItemTracking } from "../lib/track"; // self-learning signals

const craftOf = (r: { features: Record<string, unknown> }) => {
  const c = r.features?.craft as Craft | undefined;
  return c && c.techniques?.length ? c : null;
};
/** Only flag an item the self-check still scored low after its one automatic retry. */
const lowQuality = (f: Record<string, unknown> | undefined) => {
  const q = f?.quality as { score?: number; issues?: string[] } | undefined;
  return typeof q?.score === "number" && q.score < 60 && !!q.issues?.length; // no issues left: the checker's fixes covered it
};

const fmt = (n: number | null | undefined) => (n == null ? null : Intl.NumberFormat("en", { notation: "compact" }).format(n));

/* On desktop (≥1280) items with media get two columns — the media sticky on the left, the reading on the right — in a
 * frame wider than the 720px column, centred in the space right of the shell's 248px rail. */
const WIDE = "xl:[--wide:min(1120px,calc(100vw_-_var(--rail-w)_-_64px))] xl:w-(--wide) xl:ml-[calc((var(--content-w)_-_2*var(--gutter)_-_var(--wide))/2)]";

export default function ReelPage() {
  const id = Number(useParams().id);
  const nav = useNavigate();
  const qc = useQueryClient();
  const seed = seedCard(useLocation().state, id);
  const key = ["reel", id];
  const reel = useApi<ItemDetail>(key, () => api.reel(id) as Promise<ItemDetail>, {
    // poll while it's being understood
    refetchInterval: (q) => (q.state.data?.status === "queued" || q.state.data?.status === "processing" ? 4000 : false),
  });
  const related = useApi(["related", id], () => api.related(id));
  const me = useMe();
  const [topicSheet, setTopicSheet] = useState(false);
  const [seek, setSeek] = useState<Seek>(null);
  useItemTracking(id); // learning: opened + dwell seconds
  const r = reel.data && reel.data.id === id ? reel.data : null;
  const card = r ?? seed;
  // "Watch the moment" links (e.g. from Recall) open the item at ?t=<seconds>.
  const startAt = Number(useSearchParams()[0].get("t"));
  const hasVideo = Boolean(r?.video_url || r?.audio_url); // audio saves seek their player the same way
  useEffect(() => {
    if (hasVideo && startAt > 0) setSeek({ t: startAt, n: Date.now() });
  }, [hasVideo, startAt]);
  // When processing finishes, its connections are new too.
  const status = r?.status;
  useEffect(() => { if (status === "ready") qc.invalidateQueries({ queryKey: ["related", id] }); }, [status, id, qc]);

  // Deleted (even if the list handed us its card): say so, no retry. Other failures without anything to show: the
  // shared error state (offline / Mac unreachable / server trouble) with a retry that can actually help.
  if (isNotFound(reel.error)) {
    return <><TopBar back /><NotFound title="This save was deleted">It's no longer in your library — it may have been deleted on another device.</NotFound></>;
  }
  if (!card) {
    if (reel.isPending) return <><TopBar back /><ItemSkeleton /></>;
    return <><TopBar back /><ErrorState error={reel.error} onRetry={() => reel.refetch()} /></>;
  }

  const reload = () => { reel.refetch(); };
  // Viewers (every vault holding it is view-only for you) get a read-only page: stars and your note still work.
  const canEdit = r?.can_edit !== false;
  const refs = r?.vaults ?? [];
  const inShared = refs.some((v) => v.kind === "shared");
  const setReel = (fn: (cur: ItemDetail) => ItemDetail) => qc.setQueryData<ItemDetail>(key, (cur) => (cur ? fn(cur) : cur));
  async function act(fn: () => Promise<unknown>, msg?: string, after?: () => void) {
    try { await fn(); if (msg) toast(msg); after?.(); } catch (e) { toast(errorText(e) ?? "Something went wrong"); }
  }
  // PATCH answers keep the fields the page needs; never drop creator_id on the way.
  const setData = (d: ReelDetail) => setReel((cur) => ({ ...cur, ...d }));
  const patchPoint = (pid: number, patch: Partial<InsightT>) => setReel((cur) => ({ ...cur, insights: updatePoint(cur.insights, pid, patch) }));

  // Optimistic: the highlight sweeps in immediately; roll back if the server says no.
  async function star(p: InsightT) {
    const on = !p.in_recall;
    buzz(on ? [6, 40, 10] : 6);
    patchPoint(p.id, { in_recall: on });
    try {
      const res = await api.setRecall(p.id, on);
      patchPoint(p.id, { in_recall: res.in_recall });
      toast(on ? "Added to Recall" : "Removed from Recall");
    } catch (e) {
      patchPoint(p.id, { in_recall: !on });
      toast(`Couldn't update Recall — ${errorText(e)}`);
    }
  }
  async function practice(p: InsightT) {
    buzz(8);
    patchPoint(p.id, { practicing: true });
    try { await api.planPractice(p.id); toast("Added to this week"); }
    catch (e) { patchPoint(p.id, { practicing: false }); toast(`Couldn't add it — ${errorText(e)}`); }
  }
  async function share() {
    const title = card!.title || card!.source_title || "A save from Scrollback";
    const url = card!.url || location.href;
    try {
      if (navigator.share) await navigator.share({ title, url });
      else { await navigator.clipboard.writeText(url); toast("Link copied"); }
    } catch { /* cancelled */ }
  }
  async function shareNotes() {
    if (!r) return;
    const title = card!.title || card!.source_title || "Notes";
    const text = itemNotes({ title: card!.title || card!.source_title, url: card!.url, summary: r.summary, insights: r.insights,
      techniques: craftOf(r)?.techniques });
    try { if (await shareText(title, text) === "copied") toast("Notes copied"); }
    catch (e) { toast(`Couldn't copy the notes — ${errorText(e)}`); }
  }
  const retry = (msg = "Processing again") => act(() => api.retry(id), msg, reload);
  // No restore endpoint yet, so a real confirmation rather than an undo toast (see WAVE2 report).
  async function remove() {
    const editableRefs = refs.filter((v) => v.role === "owner" || v.role === "editor");
    const stays = refs.length > editableRefs.length; // still in a vault you only view: it isn't deleted
    const ok = await confirmDialog(inShared || refs.length > 1 ? {
      title: "Remove this save?",
      body: stays ? `It leaves ${listNames(editableRefs.map(vaultName))}. It stays in the vaults you only view.`
        : `It leaves ${listNames(editableRefs.map(vaultName))}, so everyone in them loses it. Its key points, Recall cards and notes go with it. This can't be undone.`,
      confirm: "Remove", danger: true,
    } : {
      title: "Delete this save?", body: "Its key points, Recall cards and your note go with it. This can't be undone.",
      confirm: "Delete", danger: true,
    });
    if (!ok) return;
    await act(() => api.deleteReel(id), "Deleted", () => {
      nav("/", { replace: true });
      qc.removeQueries({ queryKey: key });
      ["paged", "today", "topics", "sources", "collections", "stats"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    });
  }
  const openSource = () => track({ kind: "source_open", reel_id: id });

  // Seek the video; on phones bring it back into view first (on desktop it's sticky beside the text).
  // Audio saves seek their player instead, scrolling it back into view when it's gone off screen.
  const jump = r?.video_url ? (t: number) => {
    setSeek((p) => ({ t, n: (p?.n ?? 0) + 1 }));
    const el = document.getElementById("item-media");
    if (el && el.getBoundingClientRect().bottom < 120) scrollTo({ top: 0, behavior: smooth() });
  } : r?.audio_url ? (t: number) => {
    setSeek((p) => ({ t, n: (p?.n ?? 0) + 1 }));
    const el = document.getElementById("item-audio");
    if (el && (el.getBoundingClientRect().bottom < 120 || el.getBoundingClientRect().top > innerHeight)) el.scrollIntoView({ block: "center", behavior: smooth() });
  } : undefined;

  const title = card.title || card.source_title || placeholderTitle(card, kindLabel(card.kind));
  const origin = originName(card, kindLabel(card.kind)); // "Open the original on arxiv.org" for documents and audio
  const stats = r ? [fmt(r.metrics?.views) && `${fmt(r.metrics?.views)} views`, fmt(r.metrics?.likes) && `${fmt(r.metrics?.likes)} likes`].filter(Boolean) as string[] : [];
  const dur = fmtDuration(r?.duration_s);
  const entities = entitiesOf(r?.features);
  const media = hasMedia(card, r);
  const craft = r ? craftOf(r) : null;
  const audience = audienceOf(r?.features);

  // "Open on …" lives in the top bar (and the footer link), not a third time in the menu.
  const menu: MenuAction[] = [
    ...(r && (r.insights.length || craft) ? [{ key: "notes", label: "Share notes", icon: menuIcons.notes, run: shareNotes }] : []),
    { key: "share", label: "Share link", icon: menuIcons.share, run: share },
    ...(canEdit ? [
      { key: "retry", label: "Process again", icon: menuIcons.retry, run: () => retry() },
      { key: "delete", label: inShared || refs.length > 1 ? "Remove…" : "Delete", icon: menuIcons.delete, danger: true, run: remove },
    ] : []),
  ];

  const titleEl = (
    <h1 lang={langOf(title)} className={cn("font-display font-semibold text-balance text-foreground [&:lang(hi)]:font-sans",
      media ? "text-title xl:text-[34px] xl:leading-[38px] xl:tracking-[-0.032em] [&:lang(hi)]:leading-[38px]"
        : "text-[32px] leading-[36px] tracking-[-0.034em] xl:text-[40px] xl:leading-[44px] [&:lang(hi)]:leading-[44px]")}>
      {title}
    </h1>
  );
  const creator = card.creator_handle
    ? (r?.creator_id
      ? <Link to={`/creators/${r.creator_id}`} className="relative font-semibold text-foreground after:absolute after:-inset-y-3 after:-inset-x-1 after:content-[''] hover:underline hover:underline-offset-2 active:opacity-60">{at(card.creator_handle, card.kind)}</Link>
      : <span className="font-semibold text-foreground/85">{at(card.creator_handle, card.kind)}</span>)
    : null;
  const meta = (
    <Dots className="mt-2.5">
      {media && <span className="inline-flex items-center gap-1.5 [&_svg]:size-[15px]"><Icon name={card.kind} />{creator ?? kindLabel(card.kind)}</span>}
      {!media && creator && card.kind !== "hn" && at(card.creator_handle!, card.kind) !== sourceHost(card) && creator}
      <span>saved {timeAgo(card.created_at)}</span>
      {dur && <span className="tabular">{dur}</span>}
      {stats.map((s) => <span key={s} className="tabular">{s}</span>)}
    </Dots>
  );
  const topics = r?.topics ?? card.topics;

  const head = (
    <header className={cn(media && "mt-5 xl:mt-1")}>
      {topics.length > 0 && media && (
        <div className="mb-2 flex flex-wrap gap-x-3 gap-y-1 text-meta">
          {topics.slice(0, 2).map((t) => <TopicLink key={t.id} t={t} />)}
        </div>
      )}
      {titleEl}
      {media && meta}
    </header>
  );

  const body = (
    <>
      {card.status === "failed" && <Failed r={r ?? card} onRetry={() => retry("Retrying")} onDelete={remove} />}
      {(card.status === "queued" || card.status === "processing") && <Processing r={r ?? card} />}
      {r?.partial && r.status === "ready" && <Partial onRetry={() => retry("Trying the full download")} />}
      {r?.features?.quick === true && r.status === "ready" && <QuickImported canEdit={canEdit} onUnderstand={() => act(() => importsApi.understandItem(id), "Understanding it — notes in a minute or two", reload)} />}
      {card.sample && <SampleNote className="mt-5" />}
      {r?.audio_url && <AudioPlayer src={r.audio_url} seek={seek} />}

      {card.summary && (
        <p lang={langOf(card.summary)} className="mt-5 font-serif text-[18px] leading-[30px] text-foreground text-pretty [&:lang(hi)]:leading-[34px]">
          {card.summary}
        </p>
      )}
      {lowQuality(r?.features) && <p className="mt-2 text-meta text-muted-foreground">Some details may be off — the source was hard to read.</p>}
      {r?.document && <DocumentFacts doc={r.document} />}

      {!r ? <BodySkeleton /> : <>
        {r.insights.length > 0 && <KeyPoints points={r.insights} onStar={star} onPractice={practice} onSeek={jump} sourceUrl={card.url} onPatch={patchPoint} canEdit={canEdit} />}
        {r.outline && r.outline.length > 0 && <Outline parts={r.outline} />}
        {craft && <HowMade craft={craft} onSeek={jump} sourceUrl={card.url} />}
        {audience && <InComments audience={audience} />}
        {r.status === "ready" && <Deeper reelId={r.id} initial={r.deeper} canEdit={canEdit} />}
        <Connected items={related.data?.items ?? []} reelId={id} />

        <section aria-label="Topics and tags">
          <SectionLabel>Filed under</SectionLabel>
          <div className="flex flex-wrap items-center gap-1.5">
            {r.topics.map((t) => (
              <Link key={t.id} to={`/topics/${t.id}`} className={cn(chipVariants({ tone: "topic" }), `tc-${topicHue(t.name)}`)}>
                <i aria-hidden className="size-2 rounded-[2px] bg-(--tc)" />{t.name}
              </Link>
            ))}
            {!r.topics.length && <span className="mr-1 text-sm text-muted-foreground">No topic yet.</span>}
            {canEdit && <button type="button" onClick={() => setTopicSheet(true)} className={chipVariants({ tone: "ghost" })}>
              <PencilLine />{r.topics.length ? "Edit" : "Choose topics"}
            </button>}
          </div>
          {(r.tags.length > 0 || entities.length > 0) && <div className="mt-3"><TagChips tags={r.tags} entities={entities} /></div>}
          <SectionLabel>Your collections</SectionLabel>
          <CollectionPicker reelId={r.id} value={r.collections ?? []} onError={(m) => toast(m)}
            onChange={(c) => setReel((cur) => ({ ...cur, collections: c }))} />
        </section>

        {(inShared || hasShared(me.data?.vaults)) && refs.length > 0 && (
          <InVaults reelId={r.id} refs={refs} mine={me.data?.vaults ?? []}
            onChange={(vaults) => { setReel((cur) => ({ ...cur, vaults })); qc.invalidateQueries({ queryKey: ["me"] }); }}
            onDeleted={() => { nav("/", { replace: true }); qc.removeQueries({ queryKey: key }); ["paged", "today", "topics", "sources", "stats", "me"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); }} />
        )}

        <NoteField key={r.id} id={r.id} initial={r.note ?? ""} private={inShared} />

        <SourceDrawer key={`src-${r.id}`} r={r} onSeek={jump} />

        {card.url && (
          <a href={card.url} target="_blank" rel="noreferrer" onClick={openSource}
            className="group mt-6 flex min-h-11 items-center gap-2 text-sm font-semibold text-muted-foreground hover:text-foreground">
            <Icon name={card.kind} className="size-4" />Open the original on {origin}
            <ArrowUpRight className="size-4 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
          </a>
        )}
      </>}
    </>
  );

  const bar = (
    <TopBar back>
      {card.url && <IconButton label={`Open on ${origin}`} className="text-foreground/80" asChild>
        <a href={card.url} target="_blank" rel="noreferrer" onClick={openSource}><ArrowUpRight /></a>
      </IconButton>}
      <ItemMenu actions={menu} />
    </TopBar>
  );

  return (
    <div className={cn("pb-6", media && WIDE)}>
      {bar}
      {media ? (
        <div className={cn("xl:grid xl:gap-14 xl:pt-2", (card.thumb_aspect || "portrait") === "portrait" && !r?.image_urls.length
          ? "xl:grid-cols-[minmax(0,420px)_minmax(0,1fr)]" : "xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]")}>
          <aside aria-label="Media" className="xl:sticky xl:top-[72px] xl:self-start">
            <Hero card={card} r={r} seek={seek} />
          </aside>
          <article className="min-w-0">{head}{body}</article>
        </div>
      ) : (
        <article>
          <Masthead card={card}>
            {topics.length > 0 && <div className="mb-2.5 flex flex-wrap gap-x-3 gap-y-1 text-meta">{topics.slice(0, 2).map((t) => <TopicLink key={t.id} t={t} />)}</div>}
            {titleEl}
            {meta}
          </Masthead>
          {body}
        </article>
      )}
      {topicSheet && r && <TopicPicker r={r} onClose={() => setTopicSheet(false)} onSaved={(d) => { setData(d); setTopicSheet(false); toast("Topics updated"); }} />}
    </div>
  );
}

/** Topic name with its hue dot, sized for the eyebrow above the title. */
function TopicLink({ t }: { t: { id: number; name: string } }) {
  return (
    <Link to={`/topics/${t.id}`} className={cn("relative inline-flex items-center gap-1.5 font-semibold text-(--tc-ink) after:absolute after:-inset-y-3 after:-inset-x-1 after:content-[''] active:opacity-60", `tc-${topicHue(t.name)}`)}>
      <i aria-hidden className="size-[7px] rounded-[2px] bg-(--tc)" />{t.name}
    </Link>
  );
}

function BodySkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading">
      <Skeleton className="mt-9 h-4 w-28" />
      {[92, 80, 86].map((w, i) => (
        <div key={i} className="mt-6 flex gap-3.5">
          <Skeleton className="h-6 w-4" />
          <div className="flex-1">
            <Skeleton className="h-[17px]" style={{ width: `${w}%` }} />
            <Skeleton className="mt-2.5 h-[17px]" style={{ width: `${w - 30}%` }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function ItemSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading">
      <Skeleton className="-mx-(--gutter) h-[min(58svh,500px)] rounded-none" />
      <Skeleton className="mt-5 h-7 w-[85%]" />
      <Skeleton className="mt-2 h-7 w-[55%]" />
      <Skeleton className="mt-4 h-3 w-[45%]" />
      <BodySkeleton />
    </div>
  );
}
