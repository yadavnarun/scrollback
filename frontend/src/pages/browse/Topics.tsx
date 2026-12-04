/** Browse → Topics: your collections (a strip of folders), then the topic index. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, Clapperboard, Folder, FolderOpen, Hammer, Lightbulb, Sparkles } from "lucide-react";
import { Empty, errorText, List, SectionLabel, topicHue, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Topic } from "@/lib/api";
import { collectionsApi, type CollectionT } from "@/lib/collections";
import { langOf } from "@/lib/item";
import { cn } from "@/lib/utils";
import { FilterBox, ROW, RowEnd, SuggestedDot, TabError } from "./parts";
import { useMe } from "@/components/vaults";

/* ---------------------------------------------------------------------------------------------
 * Collections: the owner's own buckets, as a strip of little folders above the AI's topics.
 * ------------------------------------------------------------------------------------------- */

const COLLECTION_ICON: [RegExp, typeof Folder][] = [
  [/diy|build|make|fix/i, Hammer], [/project/i, FolderOpen], [/content|idea|video|post/i, Clapperboard],
  [/learn|study|read/i, BookOpen], [/idea/i, Lightbulb],
];
const iconFor = (name: string) => COLLECTION_ICON.find(([re]) => re.test(name))?.[1] ?? Folder;

export function Collections() {
  const c = useApi(["collections"], () => collectionsApi.list());
  if (c.isPending) {
    return (
      <div className="mt-9 flex gap-3 overflow-hidden pt-2.5" aria-busy="true" aria-label="Loading collections">
        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[104px] w-[150px] flex-none rounded-2xl" />)}
      </div>
    );
  }
  const all = c.data ?? [];
  if (!all.length) return null;
  return (
    <section aria-labelledby="br-cols">
      <SectionLabel count={all.length}><span id="br-cols">Your collections</span></SectionLabel>
      {/* Phones: a strip of little folders (fades at the right edge when it scrolls). Tablet and up: rows, never a
          grid of identical cards. */}
      <div className={cn("no-scrollbar -mx-(--gutter) flex snap-x scroll-px-(--gutter) gap-3 overflow-x-auto px-(--gutter) pt-2.5 pb-1 md:hidden",
        all.length > 2 && "[mask-image:linear-gradient(to_right,#000_calc(100%-32px),transparent)]")}>
        {all.map((x, i) => <FolderCard key={x.id} c={x} i={i} />)}
        <span aria-hidden className="w-px flex-none" />
      </div>
      <List className="hidden md:block">{all.map((x) => <FolderRow key={x.id} c={x} />)}</List>
    </section>
  );
}

function FolderCard({ c, i }: { c: CollectionT; i: number }) {
  const I = iconFor(c.name);
  return (
    <Link to={`/list?collection=${c.id}&title=${encodeURIComponent(c.name)}`}
      className={cn(
        "group relative flex min-h-[104px] w-[150px] flex-none snap-start flex-col rounded-2xl rounded-tl-none bg-muted px-3.5 pt-3 pb-3 press",
        // the folder's tab
        "before:absolute before:-top-2.5 before:left-0 before:h-3 before:w-16 before:rounded-t-[10px] before:bg-muted before:content-['']",
        "hover:bg-secondary active:bg-secondary hover:before:bg-secondary active:before:bg-secondary animate-rise",
      )}
      style={{ animationDelay: `${i * 24}ms` }}>
      <I className="size-[18px] text-muted-foreground" strokeWidth={1.75} aria-hidden />
      <span className="mt-auto pt-3 font-display text-[17px] leading-[21px] font-semibold tracking-[-0.014em] text-foreground">{c.name}</span>
      <span className="mt-1 flex flex-wrap items-center gap-x-2 text-meta font-medium text-muted-foreground">
        <span className="tabular">{c.count ? `${c.count} filed` : "Empty"}</span>
        {c.suggested > 0 && (
          <span className="inline-flex items-center gap-1.5 tabular text-foreground/80">
            <SuggestedDot />{c.suggested} suggested
          </span>
        )}
      </span>
    </Link>
  );
}

function FolderRow({ c }: { c: CollectionT }) {
  const I = iconFor(c.name);
  return (
    <Link to={`/list?collection=${c.id}&title=${encodeURIComponent(c.name)}`} className={ROW}>
      <span aria-hidden className="grid size-10 flex-none place-items-center rounded-[12px] bg-muted text-muted-foreground"><I className="size-[19px]" strokeWidth={1.75} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{c.name}</span>
        <span className="flex flex-wrap items-center gap-x-2 text-meta font-medium text-muted-foreground">
          <span className="tabular">{c.count ? `${c.count} filed` : "Nothing filed yet"}</span>
          {c.suggested > 0 && <span className="inline-flex items-center gap-1.5 tabular"><SuggestedDot />{c.suggested} suggested</span>}
        </span>
      </span>
      <RowEnd />
    </Link>
  );
}

/* ---------------------------------------------------------------------------------------------
 * Topics: an index, not a card grid. Name … leader … hue tab with the count; bigger topics set bigger.
 * ------------------------------------------------------------------------------------------- */

const TIER = {
  lg: "font-display text-[1.5rem] leading-[1.75rem] font-semibold tracking-[-0.028em]",
  md: "font-display text-heading font-semibold",
  sm: "font-display text-[1.0625rem] leading-[1.375rem] font-semibold tracking-[-0.012em]",
};
const tierOf = (n: number, max: number) => (n >= max * 0.75 ? "lg" : n >= max * 0.4 ? "md" : "sm");

export function Topics() {
  const topics = useApi(["topics"], () => api.topics());
  const [q, setQ] = useState("");

  if (topics.isPending) return <IndexSkeleton />;
  if (topics.error && !topics.data) return <TabError error={topics.error} retry={() => topics.refetch()} />;
  const all = topics.data ?? [];
  if (!all.length) {
    return <Empty title="No topics yet" icon={<Sparkles />}>Topics appear on their own as your saves are understood — save a few things and come back.</Empty>;
  }
  const max = Math.max(...all.map((t) => t.count), 1);
  const total = all.reduce((s, t) => s + t.count, 0);
  const list = all.filter((t) => t.name.toLowerCase().includes(q.trim().toLowerCase()));

  return (
    <section aria-labelledby="br-topics">
      <SectionLabel count={all.length}><span id="br-topics">Topics</span></SectionLabel>
      <Spectrum topics={all} total={total} />
      {all.length > 8 && <div className="mt-4"><FilterBox value={q} onChange={setQ} label="Filter topics" /></div>}
      {!list.length && <Empty title="No topic by that name" className="py-10">Try a shorter word — or search everything instead.</Empty>}
      <ol className="mt-3 md:grid md:grid-cols-2 md:items-baseline md:gap-x-10">
        {list.map((t, i) => <IndexRow key={t.id} t={t} tier={tierOf(t.count, max)} i={i} />)}
      </ol>
      <Tidy n={all.length} />
    </section>
  );
}

/** One thin bar: your library split by topic, in each topic's hue. Decorative — the index below has the numbers. */
function Spectrum({ topics, total }: { topics: Topic[]; total: number }) {
  return (
    <div aria-hidden className="flex h-2 gap-[3px] overflow-hidden rounded-full">
      {topics.map((t) => (
        <span key={t.id} className={cn(`tc-${topicHue(t.name)}`, "h-full rounded-[2px] bg-(--tc) first:rounded-l-full last:rounded-r-full")}
          style={{ flexGrow: t.count, flexBasis: 0, minWidth: 6 }} title={`${t.name}: ${t.count}`} />
      ))}
      {!total && <span className="h-full flex-1 bg-muted" />}
    </div>
  );
}

function IndexRow({ t, tier, i }: { t: Topic; tier: keyof typeof TIER; i: number }) {
  return (
    <li className={cn(`tc-${topicHue(t.name)}`, "animate-rise")} style={{ animationDelay: `${Math.min(i, 12) * 22}ms` }}>
      <Link to={`/topics/${t.id}`} className={cn("group -mx-2.5 block rounded-xl px-2.5 transition-colors duration-150 hover:bg-muted/50 active:bg-muted",
        tier === "lg" ? "py-3.5" : tier === "md" ? "py-3" : "py-2.5")}>
        <span className="flex items-baseline gap-2.5">
          <span className={cn("min-w-0 text-foreground text-balance", TIER[tier])} lang={langOf(t.name)}>{t.name}</span>
          <span aria-hidden className="mb-[0.3em] min-w-4 flex-1 self-end border-b border-dotted border-subtle-foreground/60" />
          <span className="tabular inline-flex h-6 min-w-8 flex-none items-center justify-center rounded-md bg-(--tc)/16 px-2 text-[13px] font-bold text-(--tc-ink)"
            aria-label={`${t.count} ${t.count === 1 ? "save" : "saves"}`}>{t.count}</span>
        </span>
        {t.description && (
          <span className="mt-0.5 block max-w-[52ch] font-serif text-[14.5px] leading-[21px] text-muted-foreground line-clamp-2">{t.description}</span>
        )}
      </Link>
    </li>
  );
}

function IndexSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading topics" className="mt-9">
      <Skeleton className="mb-5 h-4 w-24" />
      <Skeleton className="h-2 w-full rounded-full" />
      {[0.7, 0.55, 0.45, 0.4, 0.35].map((w, i) => (
        <div key={i} className="py-3" style={{ opacity: 1 - i * 0.15 }}>
          <div className="flex items-center gap-3"><Skeleton className="h-6" style={{ width: `${w * 100}%` }} /><span className="flex-1" /><Skeleton className="h-6 w-8" /></div>
          <Skeleton className="mt-2 h-3.5 w-3/5" />
        </div>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------------------------------------
 * Tidy: topic merge suggestions. Quiet, at the very bottom.
 * ------------------------------------------------------------------------------------------- */

type Suggestion = Awaited<ReturnType<typeof api.topicSuggestions>>[number];

function Tidy({ n }: { n: number }) {
  const qc = useQueryClient();
  // Topics are one shared taxonomy: only the instance owner tidies them.
  const owner = useMe().data?.user.role === "owner";
  const sugg = useApi(["topic-suggestions"], () => api.topicSuggestions(), { enabled: owner });
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const list = sugg.data ?? [];
  if (!owner || (!list.length && n < 4)) return null;

  async function act(id: number, action: "accept" | "dismiss") {
    qc.setQueryData<Suggestion[]>(["topic-suggestions"], (s) => (s ?? []).filter((x) => x.id !== id)); // optimistic
    try { await api.actOnSuggestion(id, action); qc.invalidateQueries({ queryKey: ["topics"] }); }
    catch (e) { setNote(errorText(e)); sugg.refetch(); }
  }

  return (
    <div className="mt-10 border-t border-border pt-4">
      {list.length ? (
        <>
          <div className="eyebrow">Tidy up topics</div>
          {list.map((s) => (
            <div key={s.id} className="py-3 [&+&]:border-t [&+&]:border-dashed [&+&]:border-border">
              <p className="text-[15px] text-foreground/85">Merge <b className="font-semibold text-foreground">{s.from_name}</b> into <b className="font-semibold text-foreground">{s.into_name}</b>?</p>
              {s.reason && <p className="mt-0.5 text-meta text-muted-foreground">{s.reason}</p>}
              <div className="mt-2 flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => act(s.id, "accept")}>Merge</Button>
                <Button size="sm" variant="ghost" onClick={() => act(s.id, "dismiss")}>Keep both</Button>
              </div>
            </div>
          ))}
        </>
      ) : (
        <Button size="sm" variant="ghost" className="-ml-3" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await api.runTidy(); setNote("Looking for topics to merge — check back in a minute."); }
          catch (e) { setNote(errorText(e)); } finally { setBusy(false); }
        }}>
          <Sparkles />Suggest topic merges
        </Button>
      )}
      {note && <p className="mt-1.5 text-meta text-muted-foreground" role="status">{note}</p>}
    </div>
  );
}
