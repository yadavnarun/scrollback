import { useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { History, MessageCircle, Search as SearchIcon, SearchX, X } from "lucide-react";
import {
  Chip, ChipRow, chipVariants, Empty, ErrorState, Icon, IconButton, isNetworkError, List, OfflineNote, PageHeader, SectionLabel, SkeletonRows, Spinner, TagChips,
  topicHue, useApi,
} from "../components/kit";
import { Button } from "../components/ui/button";
import { api, type ReelCard as Card } from "../lib/api";
import { browseApi } from "../lib/browse";
import { langOf } from "../lib/item";
import { loadRecent, pickResults, pushRecent, queryTerms, removeRecent, topicFacets } from "../lib/search";
import { kindLabel } from "../lib/share";
import { cn } from "../lib/utils";
import { SearchRow } from "./search/SearchRow";
import { track } from "../lib/track"; // self-learning signals
import { ScopeSwitcher, useScopeLabel } from "../components/vaults";

const KINDS = ["instagram", "youtube", "tiktok", "x", "reddit", "hn", "bluesky", "web", "document", "audio", "image"];

export default function Search() {
  const [params, setParams] = useSearchParams();
  const initialQ = useRef(params.get("q") || "");
  const [q, setQ] = useState(initialQ.current);
  const [kind, setKind] = useState<string | null>(params.get("kind"));
  const [topic, setTopic] = useState<{ id: number; name: string } | null>(() => {
    const id = Number(params.get("topic")); return id ? { id, name: params.get("tname") || "Topic" } : null;
  });
  // What is searched: the box once it settles (a cleared box clears at once). Saves containing the words show right
  // away; the full search, which reads for meaning and costs far more, waits for a real pause in typing.
  const [term, setTerm] = useState(initialQ.current.trim());
  const [fullTerm, setFullTerm] = useState(term);
  const topics = useApi(["topics"], () => api.topics());
  const sources = useApi(["sources"], () => api.sources());
  const stats = useApi(["stats"], () => api.stats());
  const tags = useApi(["search", "tags"], () => browseApi.tags().catch(() => []));
  const [recent, setRecent] = useState(() => loadRecent());
  const { scope, label: scopeLabel } = useScopeLabel();
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const t = q.trim();
    if (!t) { setTerm(""); setFullTerm(""); return; }
    const h = setTimeout(() => setTerm(t), 150);
    const full = setTimeout(() => setFullTerm(t), 450);
    return () => { clearTimeout(h); clearTimeout(full); };
  }, [q]);

  useEffect(() => {
    const p: Record<string, string> = {};
    if (term) p.q = term;
    if (kind) p.kind = kind;
    if (topic) { p.topic = String(topic.id); p.tname = topic.name; }
    setParams(p, { replace: true });
  }, [term, kind, topic]); // eslint-disable-line react-hooks/exhaustive-deps

  // Results live in the query cache, so Back from a result shows them at once (no empty list, no second search).
  const filters = { kinds: kind ? [kind] : undefined, topicIds: topic ? [topic.id] : undefined };
  const opts = { placeholderData: keepPreviousData, staleTime: 5 * 60_000, refetchOnWindowFocus: false };
  const res = useApi(["search", fullTerm, kind, topic?.id ?? null], // + { scope } (lib/scope.ts)
    () => api.search(fullTerm, filters).then((r) => ({ ...r, term: fullTerm })), { enabled: !!fullTerm, ...opts });
  const words = useApi(["search-words", term, kind, topic?.id ?? null],
    () => api.search(term, { ...filters, quick: true }).then((r) => ({ ...r, term })), { enabled: !!term, ...opts });
  const { data, partial } = pickResults(term, { data: res.data, stale: res.isPlaceholderData }, { data: words.data, stale: words.isPlaceholderData });
  const items = data?.items ?? null;
  const shownFor = data?.term ?? "";
  const interpreted = data?.interpreted_as ?? null;
  const loading = !!term && (res.isFetching || fullTerm !== term);
  const error = term ? res.error : null;

  // Remember a search only once the query has settled, not every keystroke.
  useEffect(() => {
    const term = q.trim();
    if (term.length < 3) return;
    const t = setTimeout(() => setRecent(pushRecent(term)), 2000);
    return () => clearTimeout(t);
  }, [q]);

  const terms = useMemo(() => queryTerms(shownFor, interpreted), [shownFor, interpreted]);
  const facets = useMemo(() => topicFacets(items ?? []), [items]);
  const haveKinds = new Set((sources.data ?? []).map((s) => s.kind));
  const typing = q.trim() !== shownFor && q.trim() !== "";
  const stale = !!items && (typing || (!partial && (loading || res.isPlaceholderData)));
  const idle = !q.trim();
  const filtered = !!kind || !!topic;

  const run = (term: string) => { setQ(term); input.current?.blur(); };

  return (
    <>
      <PageHeader title="Search" className="pb-1"
        eyebrow={stats.data?.ready ? `Every word of ${stats.data.ready} save${stats.data.ready === 1 ? "" : "s"}${scope === "all" ? "" : ` in ${scopeLabel}`}` : " "}>
        <ScopeSwitcher />
      </PageHeader>

      {/* the field sticks under the status bar once the masthead scrolls away */}
      <div className="sticky top-0 z-10 -mx-(--gutter) bg-background/88 px-(--gutter) pt-[calc(env(safe-area-inset-top)+8px)] pb-1.5 backdrop-blur-xl backdrop-saturate-150">
        <label className="searchbar group/f flex h-14 cursor-text items-center gap-3 rounded-2xl bg-muted pr-1.5 pl-4 transition-[background-color,box-shadow] duration-200 focus-within:bg-card focus-within:shadow-[0_0_0_1.5px_var(--input),var(--shadow-card)]">
          <SearchIcon aria-hidden className="size-[22px] flex-none text-muted-foreground transition-colors group-focus-within/f:text-foreground" strokeWidth={2} />
          <input ref={input} type="search" autoFocus={!initialQ.current} placeholder={scope === "all" ? "Search everything you've saved" : `Search ${scopeLabel}`} value={q}
            onChange={(e) => setQ(e.target.value)} enterKeyHint="search" aria-label="Search" lang={langOf(q)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.currentTarget.blur(); if (q.trim().length >= 2) setRecent(pushRecent(q.trim())); } }}
            className="h-full min-w-0 flex-1 bg-transparent font-display text-[19px] font-medium tracking-[-0.012em] outline-none placeholder:font-sans placeholder:text-[17px] placeholder:font-normal placeholder:tracking-normal placeholder:text-subtle-foreground [&:lang(hi)]:font-sans" />
          {loading && <Spinner className="size-4 flex-none border-[1.5px]" />}
          {q && <IconButton label="Clear" className="size-10 [&_svg]:size-5" onClick={() => { setQ(""); input.current?.focus(); }}><X /></IconButton>}
        </label>

        <ChipRow className="mt-2 [mask-image:linear-gradient(to_right,#000_calc(100%-var(--gutter)),transparent)] xl:flex-wrap xl:[mask-image:none]">
          <Chip pressed={!kind} onClick={() => setKind(null)}>All</Chip>
          {KINDS.filter((k) => haveKinds.has(k)).map((k) => (
            <Chip key={k} pressed={kind === k} onClick={() => setKind(kind === k ? null : k)}><Icon name={k} />{kindLabel(k)}</Chip>
          ))}
        </ChipRow>

        {!idle && (topic || facets.length > 1) && (
          <ChipRow className="mt-1 [mask-image:linear-gradient(to_right,#000_calc(100%-var(--gutter)),transparent)] xl:flex-wrap xl:[mask-image:none]">
            {topic && !facets.some((f) => f.id === topic.id) && (
              <Chip size="sm" pressed className={`tc-${topicHue(topic.name)}`} onClick={() => setTopic(null)} aria-label={`Remove filter: ${topic.name}`}>
                <i className="size-[7px] rounded-[2px] bg-(--tc)" />{topic.name}<X />
              </Chip>
            )}
            {facets.map((f) => {
              const on = topic?.id === f.id;
              return (
                <Chip key={f.id} size="sm" pressed={on} className={`tc-${topicHue(f.name)}`} onClick={() => setTopic(on ? null : { id: f.id, name: f.name })}>
                  <i className={"size-[7px] rounded-[2px] bg-(--tc)"} />{f.name}
                  {on ? <X /> : <span className="tabular text-xs text-subtle-foreground">{f.n}</span>}
                </Chip>
              );
            })}
          </ChipRow>
        )}
      </div>

      {error && !items && <ErrorState error={error} title={isNetworkError(error) ? undefined : "Search hit a snag"} onRetry={() => res.refetch()} />}
      {loading && !items && <div className="mt-3"><SkeletonRows n={3} /></div>}

      {!idle && items && (
        <div className={cn("transition-opacity duration-200", stale && "opacity-45")} aria-busy={stale}>
          {items.length === 0 ? (
            !stale && (
              <Empty title={`Nothing matches “${shownFor}”`} icon={<SearchX />} className="py-12">
                <p>{filtered ? "Nothing with these filters. Try searching everything, or ask a question instead."
                  : "Try fewer or different words, or ask and get an answer built from what you've saved."}</p>
                <div className="mt-5 grid w-full max-w-[260px] gap-2">
                  <Button asChild className="w-full">
                    <Link to={`/ask?q=${encodeURIComponent(shownFor)}`}><MessageCircle />Ask about it</Link>
                  </Button>
                  {filtered && <Button variant="secondary" className="w-full" onClick={() => { setKind(null); setTopic(null); }}><SearchIcon />Search everything</Button>}
                </div>
              </Empty>
            )
          ) : (
            <>
              <div className="mt-3 mb-1 flex flex-wrap items-baseline gap-x-1.5 text-meta text-muted-foreground">
                <span><span className="tabular font-semibold text-foreground">{items.length}</span> result{items.length > 1 ? "s" : ""}</span>
                {partial && <span>· looking for related saves…</span>}
                {interpreted && <span lang={langOf(interpreted)}>· searched for “{interpreted}”</span>}
              </div>
              <List>{items.map((r, i) => <SearchRow key={r.id} r={r} terms={terms}
                onOpen={() => track({ kind: "search_click", reel_id: r.id, data: { q: shownFor, position: i + 1, match: r.match ?? null } })} />)}</List>
              <p className="mt-6 text-center text-meta text-muted-foreground">
                Not it? <Link to={`/ask?q=${encodeURIComponent(shownFor)}`} className="font-semibold text-foreground underline decoration-border underline-offset-4 hover:decoration-foreground">Ask instead</Link>
              </p>
            </>
          )}
          {error && <div className="mt-4 flex justify-center"><OfflineNote error={error} /></div>}
        </div>
      )}

      {idle && (
        <div className="animate-rise">
          <p className="mt-3 text-meta leading-5 text-muted-foreground">
            Reads titles, key points, transcripts, on-screen text and your notes, in English, <span lang="hi">हिंदी</span> or Hinglish.
          </p>

          {recent.length > 0 && <>
            <SectionLabel className="mt-8">Recent searches</SectionLabel>
            <List>
              {recent.map((r) => (
                <div key={r} className="relative flex items-center pr-[calc(var(--gutter)-10px)] [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+30px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']">
                  <button type="button" onClick={() => run(r)} className="flex min-h-12 min-w-0 flex-1 items-center gap-3 pl-(--gutter) text-left text-[15.5px] font-medium transition-colors active:bg-muted/70">
                    <History aria-hidden className="size-[18px] flex-none text-subtle-foreground" />
                    <span lang={langOf(r)} className="truncate">{r}</span>
                  </button>
                  <IconButton label={`Forget “${r}”`} className="[&_svg]:size-[18px]" onClick={() => setRecent(removeRecent(r))}><X /></IconButton>
                </div>
              ))}
            </List>
          </>}

          {!!topics.data?.length && <>
            <SectionLabel more={{ to: "/browse", label: "Browse" }}>Jump to a topic</SectionLabel>
            <div className="flex flex-wrap gap-2">
              {topics.data.slice(0, 10).map((t) => (
                <Link key={t.id} to={`/topics/${t.id}`} className={cn(chipVariants(), `tc-${topicHue(t.name)}`, "h-10 px-4 text-[14.5px] text-foreground/85 hover:bg-secondary")}>
                  <i className="size-2 rounded-[2px] bg-(--tc)" />{t.name}<span className="tabular text-xs font-semibold text-subtle-foreground">{t.count}</span>
                </Link>
              ))}
            </div>
          </>}

          {!!tags.data?.length && <>
            <SectionLabel more={{ to: "/browse?by=tags", label: "All tags" }}>Ideas you keep saving</SectionLabel>
            <TagChips tags={tags.data.slice(0, 14).map((t) => t.tag)} />
          </>}

          {!recent.length && topics.data?.length === 0 && (
            <Empty title="Search everything you've saved" icon={<SearchIcon />}>
              <p>Once you share a few things, you'll find them here by any word you remember.</p>
            </Empty>
          )}
        </div>
      )}
    </>
  );
}
