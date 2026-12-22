import { useMemo, useReducer, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Combine, Ellipsis, FolderOpen, Hash, Inbox, MessageCircle, PenLine, RotateCw, Scissors, Sparkles, Trash2, TriangleAlert } from "lucide-react";
import { Markdown } from "@/components/Markdown";
import {
  CitationSheet, confirmDialog, Dots, Empty, ErrorState, errorText, Glyph, IconButton, isNotFound, ItemRow, List, NotFound, promptDialog, SectionLabel, Sheet,
  SheetHeading, SheetOption, SkeletonRows, Spinner, toast, TopBar, TopicTag, topicHue, useApi, usePaged,
} from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Citation, type ListQuery } from "@/lib/api";
import { clearRun, runPending, startRun } from "@/lib/browse";
import { collectionsApi } from "@/lib/collections";
import { itemApi } from "@/lib/item-api";
import { langOf, savedCount, topTopics } from "@/lib/item";
import { kindLabel, sourceLabel } from "@/lib/share";
import { timeAgo } from "@/lib/util";
import { cn } from "@/lib/utils";
import { SuggestedDot } from "./browse/parts";
import { useMe } from "@/components/vaults";

type Head = { over: string; icon?: ReactNode; title: string; hash?: boolean; desc?: string | null };

/** One list screen for a topic, tag, technique, source, creator, month, collection or status. */
export default function ItemList() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const topicId = id ? Number(id) : params.get("topic_id") ? Number(params.get("topic_id")) : undefined;
  const query: ListQuery = useMemo(() => ({
    topic_id: topicId, kind: params.get("kind") ?? undefined, status: params.get("status") ?? undefined,
    creator_id: params.get("creator_id") ? Number(params.get("creator_id")) : undefined,
    from: params.get("from") ?? undefined, to: params.get("to") ?? undefined, tag: params.get("tag") ?? undefined,
    technique: params.get("technique") ?? undefined,
    collection_id: params.get("collection") ? Number(params.get("collection")) : undefined,
  }), [topicId, params]);
  const key = JSON.stringify(query);
  const feed = usePaged(query, key);
  const topics = useApi(["topics"], () => api.topics(), { enabled: !!topicId });
  const runKey = `topic-${topicId}`;
  const [, rerender] = useReducer((n: number) => n + 1, 0);
  // While a write-up is on its way, poll the topic until its timestamp moves on (then the button comes back).
  const detail = useApi(["topic", topicId], () => api.topic(topicId!), {
    enabled: !!topicId,
    refetchInterval: (q) => (q.state.data && runPending(runKey, q.state.data.synthesis_at) ? 5000 : false),
  });
  const collections = useApi(["collections"], () => collectionsApi.list(), { enabled: !!query.collection_id });
  const topic = topics.data?.find((t) => t.id === topicId) ?? (detail.data ? { ...detail.data } : undefined);
  const collection = collections.data?.find((c) => c.id === query.collection_id);
  const [sheet, setSheet] = useState<null | "menu" | "merge">(null);
  const [peek, setPeek] = useState<Citation | null>(null);
  const owner = (useMe().data?.user.role ?? "owner") === "owner";

  // The count matches the rows below it (Browse counts the same way: everything filed under the topic).
  const count = feed.total ?? topic?.count ?? null;
  const head: Head = topicId ? { over: "Topic", title: topic?.name ?? "", desc: topic?.description }
    : query.tag ? { over: "Tag", icon: <Hash />, title: query.tag, hash: true }
    : query.technique ? { over: "Editing technique", icon: <Scissors />, title: query.technique, desc: "Every saved video where this move shows up." }
    : query.collection_id ? { over: "Your collection", icon: <FolderOpen />, title: collection?.name ?? params.get("title") ?? "Collection", desc: collection?.description }
    : query.status === "failed" ? { over: "Library", icon: <TriangleAlert />, title: "Needs attention", desc: "Saves that couldn't be understood. Most need one tap to fix." }
    : query.kind ? { over: "Source", icon: <Glyph kind={query.kind} className="size-5 rounded-md bg-transparent [&_svg]:size-4" />, title: sourceLabel(query.kind) }
    : query.from ? { over: "Month", icon: <CalendarDays />, title: params.get("title") ?? query.from }
    : { over: "Library", title: params.get("title") ?? "Saved" };
  const mostlyIn = query.tag ? topTopics(feed.items, 3) : [];
  const hue = topicId && topic ? `tc-${topicHue(topic.name)}` : "";

  function refreshTopic() {
    qc.invalidateQueries({ queryKey: ["topics"] });
    qc.invalidateQueries({ queryKey: ["topic", topicId] });
  }
  async function rename() {
    setSheet(null);
    if (!topic) return;
    const name = await promptDialog({ title: "Rename topic", label: "Topic name", value: topic.name, confirm: "Rename" });
    if (!name || name === topic.name) return;
    try { await api.renameTopic(topic.id, name); refreshTopic(); toast("Renamed"); } catch (e) { toast(errorText(e) ?? "Couldn't rename it"); }
  }
  async function remove() {
    setSheet(null);
    if (!topic) return;
    const n = count ?? topic.count;
    const ok = await confirmDialog({
      title: `Delete “${topic.name}”?`, confirm: "Delete topic", danger: true,
      body: n ? `Only the topic goes — its ${savedCount(n)} stay in your library.` : "Only the topic goes; nothing in your library is deleted.",
    });
    if (!ok) return;
    try { await itemApi.deleteTopic(topic.id); qc.invalidateQueries({ queryKey: ["topics"] }); toast("Topic deleted"); nav("/browse", { replace: true }); }
    catch (e) { toast(errorText(e) ?? "Couldn't delete it"); }
  }
  async function write() {
    const d = detail.data;
    if (!d || runPending(runKey, d.synthesis_at)) return;
    startRun(runKey, d.synthesis_at);
    rerender();
    detail.refetch(); // starts the polling interval
    try { await api.synthesize(d.id, d.synthesis_vault_id); toast("Writing it — this page updates when it's ready"); }
    catch (e) { clearRun(runKey); rerender(); toast(errorText(e) ?? "Couldn't start it"); }
  }
  const [retrying, setRetrying] = useState(false);
  async function retryAll() {
    setRetrying(true);
    try {
      const r = await api.retryFailed();
      const rest = r.skipped ? `${r.skipped} would only fail again (the reason is on each one)` : "";
      toast(r.queued ? `Trying ${savedCount(r.queued)} again${rest ? `. ${rest}` : ""}` : rest || "Nothing to retry");
      feed.reload();
    } catch (e) { toast(errorText(e) ?? "Couldn't retry them"); }
    finally { setRetrying(false); }
  }
  const writing = !!detail.data && runPending(runKey, detail.data.synthesis_at);

  // Missing or bogus targets resolve to a not-found page, never an endless skeleton or "SOURCE / nope / 0 items".
  const missing = (topicId && isNotFound(detail.error) && !topic)
    ? { title: "That topic was merged or removed", body: "Its saves are still in your library — find them in Browse." }
    : query.kind && kindLabel(query.kind) === query.kind ? { title: "Nothing saved from there", body: "That source isn't one Scrollback knows." }
    : query.collection_id && collections.data && !collection ? { title: "That collection was removed", body: "Its saves are still in your library." }
    : null;
  if (missing) return <><TopBar back /><NotFound title={missing.title}>{missing.body}</NotFound></>;
  if (topicId && !topic && detail.error && !detail.isFetching) {
    return <><TopBar back /><ErrorState error={detail.error} onRetry={() => { detail.refetch(); topics.refetch(); }} /></>;
  }

  const suggested = collection?.suggested ?? 0;
  const empty = !feed.loading && !feed.error && feed.total === 0;

  return (
    <>
      <TopBar back>
        {topic && <>
          <IconButton label="Ask about this topic" asChild><Link to={`/ask?topic=${topic.id}`}><MessageCircle /></Link></IconButton>
          {/* topics are one shared taxonomy: renaming / merging / deleting is the instance owner's */}
          {owner && <IconButton label="Topic options" onClick={() => setSheet("menu")}><Ellipsis /></IconButton>}
        </>}
      </TopBar>

      <header className={cn("pt-2 pb-1", hue)}>
        {topicId ? (
          <div className="flex items-center gap-2">
            <i aria-hidden className="h-[7px] w-7 rounded-full bg-(--tc,var(--muted))" />
            <span className="eyebrow text-(--tc-ink,var(--muted-foreground))">Topic</span>
          </div>
        ) : (
          <div className="eyebrow flex items-center gap-1.5 [&_svg]:size-3.5">{head.icon}{head.over}</div>
        )}
        {head.title ? (
          <h1 className="mt-2 font-display text-[2.125rem] leading-[2.375rem] font-bold tracking-[-0.04em] text-balance [&:lang(hi)]:leading-[3rem]" lang={langOf(head.title)}>
            {head.hash && <span aria-hidden className="mr-0.5 font-normal text-subtle-foreground">#</span>}{head.title}
          </h1>
        ) : <Skeleton className="mt-2 h-9 w-3/5" />}
        {head.desc && <p className="mt-2 max-w-[56ch] font-serif text-[1rem] leading-6 text-muted-foreground text-pretty">{head.desc}</p>}
        <Dots className="mt-3">
          {count != null && <span className="tabular">{savedCount(count)}{query.collection_id ? " filed" : ""}</span>}
          {suggested > 0 && <span className="inline-flex items-center gap-1.5 tabular"><SuggestedDot />{suggested} suggested</span>}
          {mostlyIn.length > 0 && (
            <span className="inline-flex items-center gap-1.5">mostly in{mostlyIn.map((t, i) => <span key={t.id} className="inline-flex">{i > 0 && <span className="mr-1.5">,</span>}<TopicTag t={t} /></span>)}</span>
          )}
        </Dots>
        {query.status === "failed" && feed.items.some((r) => r.status === "failed" && r.error_code !== "gone") && (
          <Button variant="secondary" className="mt-4" onClick={retryAll} disabled={retrying} aria-busy={retrying}>
            {retrying ? <Spinner /> : <RotateCw />}Retry all
          </Button>
        )}
      </header>

      {suggested > 0 && (
        <p className="mt-4 rounded-xl bg-muted px-3.5 py-3 text-sm text-foreground/80 text-pretty">
          {suggested === 1 ? "One more save looks like it belongs" : `${suggested} more saves look like they belong`} here. Open a save and tap its suggested
          <b className="font-semibold text-foreground"> {collection?.name}</b> chip to file it.
        </p>
      )}

      {detail.data && <WhatYouKnow d={detail.data} onCite={setPeek} onRefresh={write} writing={writing} />}

      {(detail.data?.synthesis || (detail.data && detail.data.count >= 2))
        ? <SectionLabel count={count ?? undefined}>Everything saved here</SectionLabel>
        : <div className="h-4" />}
      {feed.loading && !feed.items.length && <SkeletonRows />}
      {feed.error && !feed.items.length && (
        <Empty title="Couldn't load this list"><p>{feed.error}</p><Button variant="secondary" className="mt-4" onClick={feed.reload}>Try again</Button></Empty>
      )}
      {feed.error && feed.items.length > 0 && <p role="status" className="mt-2 text-meta text-muted-foreground">{feed.error}</p>}
      {empty && (query.status === "failed"
        ? <Empty title="All clear" icon={<Sparkles />}>Everything you saved was understood.</Empty>
        : query.collection_id
          ? (suggested ? null : <Empty title="Nothing filed yet" icon={<Inbox />}>File saves here from the Collections row on any save.</Empty>)
          : <Empty title="Nothing here yet" icon={<Inbox />}>New saves that fit will show up here on their own.</Empty>)}
      <List>{feed.items.map((r) => <ItemRow key={r.id} r={r} onChanged={feed.reload} />)}</List>
      <div ref={feed.sentinel} />
      {feed.loading && feed.items.length > 0 && <SkeletonRows n={2} />}

      {sheet && topic && (
        <Sheet onClose={() => setSheet(null)} label={sheet === "menu" ? "Topic options" : "Merge into another topic"}>
          {sheet === "menu" ? <>
            <SheetOption icon={<PenLine />} onClick={rename}>Rename “{topic.name}”</SheetOption>
            <SheetOption icon={<Combine />} onClick={() => setSheet("merge")}>Merge into another topic…</SheetOption>
            <SheetOption icon={<MessageCircle />} onClick={() => nav(`/ask?topic=${topic.id}`)}>Ask about this topic</SheetOption>
            <SheetOption icon={<Trash2 />} danger onClick={remove}>Delete topic</SheetOption>
          </> : <>
            <SheetHeading>Merge into…</SheetHeading>
            <p className="-mt-1 mb-2 text-meta text-muted-foreground">Everything in “{topic.name}” moves to the topic you pick.</p>
            {(topics.data ?? []).filter((t) => t.id !== topic.id).map((t) => (
              <SheetOption key={t.id} className={`tc-${topicHue(t.name)}`}
                icon={<i aria-hidden className="ml-1.5 size-2.5 flex-none rounded-[3px] bg-(--tc)" />}
                trailing={<span className="tabular text-meta text-subtle-foreground">{t.count}</span>}
                onClick={async () => {
                  try { await api.mergeTopic(topic.id, t.id); qc.invalidateQueries({ queryKey: ["topics"] }); toast(`Merged into ${t.name}`); nav(`/topics/${t.id}`, { replace: true }); }
                  catch (e) { setSheet(null); toast(errorText(e) ?? "Couldn't merge them"); }
                }}>{t.name}</SheetOption>
            ))}
          </>}
        </Sheet>
      )}
      {peek && <CitationSheet c={peek} onClose={() => setPeek(null)} />}
    </>
  );
}

type TopicDetail = { id: number; count: number; synthesis: string | null; synthesis_citations: Citation[]; synthesis_at: string | null; new_since_synthesis: number };

function WhatYouKnow({ d, onCite, onRefresh, writing }: { d: TopicDetail; onCite: (c: Citation) => void; onRefresh: () => void; writing: boolean }) {
  if (!d.synthesis) {
    return d.count >= 2 ? (
      <section aria-labelledby="wyk" className="mt-7 rounded-2xl border border-border bg-card p-5 shadow-card dark:border-transparent">
        <div className="flex items-center gap-2 text-(--tc-ink,var(--muted-foreground))"><Sparkles className="size-4" /><span className="eyebrow text-inherit">What you know</span></div>
        <h2 id="wyk" className="mt-2 font-display text-heading font-semibold">Everything here, boiled down</h2>
        <p className="mt-1.5 mb-4 font-serif text-[15px] leading-6 text-muted-foreground">
          A short write-up of what these saves teach, with a link to each source. It writes itself once there are 3 saves — or now, if you like.
        </p>
        <Button onClick={onRefresh} disabled={writing} aria-busy={writing}>
          {writing ? <><Spinner className="size-4 border-current/30 border-t-current" />Writing it…</> : <><Sparkles />Write it now</>}
        </Button>
        {writing && <p role="status" className="mt-2 text-meta text-muted-foreground">Usually under a minute. You can leave this page.</p>}
      </section>
    ) : null;
  }
  const fresh = d.new_since_synthesis;
  return (
    <section aria-labelledby="wyk" className="mt-2">
      <div className="mt-9 mb-3 flex items-baseline gap-2">
        <h2 id="wyk" className="font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">What you know</h2>
        <span className="ml-auto text-meta font-medium text-subtle-foreground tabular">
          {timeAgo(d.synthesis_at)}{fresh ? ` · ${fresh} new since` : ""}
        </span>
      </div>
      <Markdown text={d.synthesis} citations={d.synthesis_citations} onCite={onCite} variant="reading" />
      {(fresh > 0 || writing) && (
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1">
          <Button size="sm" variant="secondary" onClick={onRefresh} disabled={writing} aria-busy={writing}>
            {writing ? <><Spinner className="size-4 border-current/30 border-t-current" />Rewriting…</> : <><RotateCw />Refresh with {fresh} new</>}
          </Button>
          {writing && <span role="status" className="text-meta text-muted-foreground">Usually under a minute.</span>}
        </div>
      )}
    </section>
  );
}
