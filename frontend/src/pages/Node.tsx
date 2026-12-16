import { lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Telescope } from "lucide-react";
import { Markdown } from "@/components/Markdown";
import { ErrorState, errorText, ItemRow, List, SectionLabel, SkeletonRows, Spinner, toast, TopBar, useApi } from "@/components/kit";
import { Check, NODE_LABEL, NodeGlyph, NodeRow } from "@/components/nodes";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Citation, type NodeDetail } from "@/lib/api";
import { timeAgo } from "@/lib/util";

const MiniGraph = lazy(() => import("@/components/MiniGraph"));

const fmt = (n: number) => Intl.NumberFormat("en", { notation: "compact" }).format(n);

/** One researched thing: a cited note, the saves that mention it (and what they said), and where to go next. */
/** Source links come from third-party search results: only ever open http(s) ones. */
const webUrl = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : undefined);

export default function NodePage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const q = useApi(["node", id], () => api.node(id), {
    refetchInterval: (s) => (s.state.data?.expanding ? 5000 : false),
  });
  const [busy, setBusy] = useState(false);
  const d = q.data;

  if (q.isPending) return <><TopBar back /><NodeSkeleton /></>;
  if (!d) {
    return <><TopBar back /><ErrorState error={q.error} onRetry={() => q.refetch()}
      notFound={{ title: "Not found", body: "It may have been removed, or the saves that mention it aren't shared with you." }} /></>;
  }

  // [n] in the note → its web source; tapping opens it
  const cites = d.source_list.map((s) => ({ n: s.n, reel_id: 0, title: s.title, creator_handle: s.site, thumb_url: null }) as Citation);
  const open = (c: Citation) => {
    const src = d.source_list.find((s) => s.n === c.n);
    const url = webUrl(src?.url);
    if (url) window.open(url, "_blank", "noopener,noreferrer");
  };
  const expand = async () => {
    setBusy(true);
    try {
      await api.expandNode(id);
      qc.setQueryData<NodeDetail>(["node", id], (x) => x && { ...x, expanding: true });
      q.refetch();
    } catch (e) { toast(errorText(e) ?? "Couldn't start that"); }
    finally { setBusy(false); }
  };
  const p = d.paper;
  const paperLine = p && [p.authors.slice(0, 3).join(", ") + (p.authors.length > 3 ? " et al." : ""), p.venue, p.year,
    p.cited_by != null ? `cited by ${fmt(p.cited_by)}` : null].filter(Boolean).join(" · ");
  const untried = d.leads.filter((l) => !d.children.some((c) => c.name.toLowerCase() === l.name.toLowerCase()));

  return (
    <>
      <TopBar back />
      <article className="animate-rise">
        <header className="flex items-start gap-3.5">
          <NodeGlyph kind={d.kind} className="mt-1 size-11 rounded-2xl [&_svg]:size-[22px]" />
          <div className="min-w-0">
            <div className="eyebrow">{NODE_LABEL[d.kind] ?? d.kind}{d.year ? ` · ${d.year}` : ""}</div>
            <h1 className="mt-1 font-display text-[28px] leading-[32px] font-semibold tracking-[-0.03em] text-balance xl:text-[34px] xl:leading-[38px]">{d.name}</h1>
            {paperLine && <p className="mt-1.5 text-meta font-medium text-muted-foreground">{paperLine}</p>}
          </div>
        </header>
        {d.parents.length > 0 && (
          <p className="mt-3 text-sm text-muted-foreground">
            Found from {d.parents.map((x, i) => <span key={x.id}>{i > 0 && ", "}<Link to={`/nodes/${x.id}`} className="font-semibold text-foreground hover:underline">{x.name}</Link></span>)}
          </p>
        )}

        {d.body && <Markdown className="mt-5" variant="reading" text={d.body} citations={cites} onCite={open} />}

        {d.facts.length > 0 && <>
          <SectionLabel>Worth remembering</SectionLabel>
          <ol className="-mt-1">
            {d.facts.map((f, i) => (
              <li key={i} className="flex gap-3 border-t border-border py-2.5 font-serif text-[16px] leading-6 first:border-t-0">
                <span className="tabular w-3 flex-none pt-px font-sans text-meta font-bold text-subtle-foreground">{i + 1}</span>
                <span>{f.text}{f.source && <button type="button" className="cite" onClick={() => open({ n: f.source! } as Citation)}
                  aria-label={`Source ${f.source}`}>{f.source}</button>}</span>
              </li>
            ))}
          </ol>
        </>}

        <SectionLabel count={d.saves.length} more={{ to: `/graph?focus=node:${id}`, label: "Graph" }}>In your saves</SectionLabel>
        <Suspense fallback={null}><MiniGraph focus={`node:${id}`} /></Suspense>
        <List className="-mt-1">
          {d.saves.map((s) => (
            <div key={s.id}>
              <ItemRow r={s} />
              {(s.mention || s.check) && (
                <div className="-mt-1.5 mb-2 ml-[calc(var(--gutter)+0px)] mr-(--gutter) border-l-2 border-border pl-3">
                  {s.mention && <p className="font-serif text-[15px] leading-[22px] text-muted-foreground italic">“{s.mention}”</p>}
                  <Check check={s.check} className="mt-1.5" />
                </div>
              )}
            </div>
          ))}
        </List>

        {d.children.length > 0 && <>
          <SectionLabel count={d.children.length}>Found by going deeper</SectionLabel>
          <List className="-mt-1">{d.children.map((c) => <NodeRow key={c.id} n={c} />)}</List>
        </>}

        {(untried.length > 0 || d.expanding) && <>
          <SectionLabel>Where to go next</SectionLabel>
          {untried.length > 0 && (
            <ul className="-mt-1 flex flex-col gap-2">
              {untried.map((l) => (
                <li key={l.name} className="text-sm leading-5">
                  <b className="font-semibold text-foreground">{l.name}</b>
                  <span className="text-muted-foreground"> · {NODE_LABEL[l.kind] ?? l.kind}{l.why ? ` — ${l.why}` : ""}</span>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-4">
            {d.expanding
              ? <p role="status" className="flex items-center gap-2.5 text-sm font-medium text-muted-foreground"><Spinner className="size-4" />Looking these up…</p>
              : d.can_edit && <Button variant="secondary" disabled={busy} onClick={expand}><Telescope />Go deeper</Button>}
          </div>
        </>}

        {d.source_list.length > 0 && <>
          <SectionLabel count={d.source_list.length}>Sources</SectionLabel>
          <ol className="-mt-1 flex flex-col">
            {d.source_list.map((s) => (
              <li key={s.n}>
                <a href={webUrl(s.url)} target="_blank" rel="noopener noreferrer"
                  className="group flex min-h-11 items-baseline gap-3 py-1.5 text-sm">
                  <span className="tabular w-4 flex-none text-meta font-bold text-subtle-foreground">{s.n}</span>
                  <span className="min-w-0 flex-1">
                    <span className="font-semibold text-foreground group-hover:underline">{s.title}</span>
                    <span className="block truncate text-meta text-muted-foreground">{s.site}</span>
                  </span>
                  <ArrowUpRight className="size-4 flex-none self-center text-muted-foreground" aria-hidden />
                </a>
              </li>
            ))}
          </ol>
          {d.researched_at && <p className="mt-3 text-meta text-subtle-foreground">Looked up {timeAgo(d.researched_at)} · AI-written from these sources; check what matters.</p>}
        </>}
      </article>
    </>
  );
}

function NodeSkeleton() {
  return (
    <div className="mt-2" aria-busy="true">
      <div className="flex gap-3.5"><Skeleton className="size-11 rounded-2xl" /><div className="flex-1"><Skeleton className="h-3 w-24" /><Skeleton className="mt-2 h-8 w-3/4" /></div></div>
      <Skeleton className="mt-6 h-4 w-full" /><Skeleton className="mt-2 h-4 w-11/12" /><Skeleton className="mt-2 h-4 w-4/5" />
      <div className="mt-8"><SkeletonRows n={2} /></div>
    </div>
  );
}
