import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowUpRight, Network, Search as SearchIcon, X } from "lucide-react";
import { GraphCanvas, NODE_COLOR, themeColor, themeIndex } from "@/components/GraphCanvas";
import { Chip, ChipRow, Empty, ErrorState, IconButton, PageHeader, TopBar, useApi } from "@/components/kit";
import { NODE_LABEL } from "@/components/nodes";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ScopeSwitcher } from "@/components/vaults";
import { api, type GraphData, type GraphNode, type NodeKind } from "@/lib/api";
import { FilterBox } from "./browse/parts";

const KIND_TEXT: Record<string, string> = {
  same_idea: "same idea", example_of: "an example of it", builds_on: "builds on it", contradicts: "disagrees",
  same_subject: "same subject", related: "related",
};

/**
 * Your library as a graph: saves coloured by theme, the things they mention that Deeper researched, and names several
 * saves share. `?focus=reel:12` (or node:4) shows one thing's neighbourhood; `?theme=3` lights up one theme.
 */
export default function GraphPage() {
  const [params, setParams] = useSearchParams();
  const focus = params.get("focus") ?? undefined;
  const themeParam = params.get("theme");
  const q = useApi(["graph", focus ?? "all"], () => api.graph(focus, 2), { staleTime: 60_000 });
  const [showNodes, setShowNodes] = useState(true);
  const [showNames, setShowNames] = useState(false);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const theme = themeParam ? Number(themeParam) : null;

  const data = useMemo<GraphData | null>(() => {
    if (!q.data) return null;
    const keep = (n: GraphNode) => n.type === "save" || (n.type === "node" && showNodes) || (n.type === "name" && showNames)
      || n.id === focusId(focus);
    const nodes = q.data.nodes.filter(keep);
    const ids = new Set(nodes.map((n) => n.id));
    return { ...q.data, nodes, edges: q.data.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) };
  }, [q.data, showNodes, showNames, focus]);

  const highlight = useMemo(() => {
    if (!data) return null;
    const f = filter.trim().toLowerCase();
    if (!f && theme == null) return null;
    return new Set(data.nodes.filter((n) => (!f || n.label.toLowerCase().includes(f))
      && (theme == null || n.theme === theme || n.subtheme === theme)).map((n) => n.id));
  }, [data, filter, theme]);

  const tIdx = useMemo(() => (q.data ? themeIndex(q.data) : new Map<number, number>()), [q.data]);
  const dark = typeof document !== "undefined" && document.documentElement.classList.contains("dark");
  const counts = q.data && {
    saves: q.data.nodes.filter((n) => n.type === "save").length,
    nodes: q.data.nodes.filter((n) => n.type === "node").length,
    links: q.data.edges.filter((e) => e.type === "link").length,
  };
  const setTheme = (id: number | null) => setParams((p) => { if (id == null) p.delete("theme"); else p.set("theme", String(id)); return p; }, { replace: true });

  return (
    <>
      {focus ? <TopBar back title="Neighbourhood" /> : (
        <PageHeader eyebrow={counts ? `${counts.saves} saves · ${counts.nodes} researched · ${counts.links} connections` : "Your library"} title="Graph">
          <ScopeSwitcher />
        </PageHeader>
      )}
      <div className="grid gap-2.5">
        <FilterBox value={filter} onChange={setFilter} label="Find in the graph" icon={<SearchIcon />} />
        <ChipRow>
          <Chip pressed={showNodes} onClick={() => setShowNodes((v) => !v)}>
            <span aria-hidden className="inline-block size-2.5 rotate-45" style={{ background: NODE_COLOR(dark) }} />Researched
          </Chip>
          <Chip pressed={showNames} onClick={() => setShowNames((v) => !v)}>
            <span aria-hidden className="inline-block size-2.5 rounded-full border-[1.5px] border-current opacity-60" />Shared names
          </Chip>
          {focus && <Chip onClick={() => setParams({}, { replace: true })}>Show everything</Chip>}
        </ChipRow>
        {!focus && q.data && q.data.themes.some((t) => t.level === 1) && (
          <ChipRow>
            {q.data.themes.filter((t) => t.level === 1).sort((a, b) => b.size - a.size).map((t) => (
              <Chip key={t.id} pressed={theme === t.id}
                onClick={() => setTheme(theme === t.id ? null : t.id)}>
                <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ background: themeColor(tIdx.get(t.id) ?? -1, dark) }} />
                {t.name}<span className="tabular opacity-60">{t.size}</span>
              </Chip>
            ))}
          </ChipRow>
        )}
      </div>

      <div className="relative -mx-(--gutter) mt-3 overflow-hidden border-y border-border bg-card md:mx-0 md:rounded-2xl md:border">
        {q.isPending ? <Skeleton className="h-[min(68dvh,720px)] w-full rounded-none" />
          : !q.data ? <ErrorState error={q.error} onRetry={() => q.refetch()} className="py-16" />
          : !data?.nodes.length ? (
            <Empty title="Nothing to connect yet" icon={<Network />}>
              <p>Save a few things — they show up here, grouped into themes, linked to each other and to what they mention.</p>
            </Empty>
          ) : (
            <GraphCanvas data={data} focus={focusId(focus)} selected={selected?.id} highlight={highlight}
              onSelect={setSelected} className="h-[min(68dvh,720px)]" />
          )}
      </div>
      {!selected && data && data.nodes.length > 0 && (
        <p className="mt-2 text-meta text-subtle-foreground">Drag to move, pinch or scroll to zoom, tap a dot to see what it is.</p>
      )}
      {selected && q.data && <Selected n={selected} data={q.data} onClose={() => setSelected(null)}
        onFocus={(f) => { setSelected(null); setParams({ focus: f }); }} />}
      <div className="h-10" />
    </>
  );
}

const focusId = (focus?: string) => {
  if (!focus) return undefined;
  const [k, ref] = focus.split(":");
  return k === "reel" ? `r${ref}` : k === "node" ? `n${ref}` : undefined;
};

/** What the tapped dot is, how it connects, and where to go. */
function Selected({ n, data, onClose, onFocus }: { n: GraphNode; data: GraphData; onClose: () => void; onFocus: (f: string) => void }) {
  const byId = new Map(data.nodes.map((x) => [x.id, x]));
  const edges = data.edges.filter((e) => e.source === n.id || e.target === n.id);
  const theme = n.theme != null ? data.themes.find((t) => t.id === n.theme) : null;
  const links = edges.filter((e) => e.type === "link").slice(0, 4);
  const mentions = edges.filter((e) => e.type === "mention" || e.type === "via" || e.type === "name").length;
  const meta = n.type === "save" ? [theme?.name, n.topic].filter(Boolean).join(" · ")
    : n.type === "node" ? `${NODE_LABEL[n.kind as NodeKind] ?? "Researched"} · mentioned by ${mentions} save${mentions === 1 ? "" : "s"}`
    : `Named in ${mentions} saves`;
  return (
    <section aria-label="Selected" className="mt-3 animate-rise rounded-2xl border border-border bg-card p-4 shadow-card">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="eyebrow">{n.type === "save" ? "Save" : n.type === "node" ? "Researched" : "Name"}</div>
          <div className="mt-1 font-display text-heading font-semibold text-balance">{n.label}</div>
          {meta && <p className="mt-0.5 text-meta font-medium text-muted-foreground">{meta}</p>}
        </div>
        <IconButton label="Close" className="-mt-1 -mr-2 size-10" onClick={onClose}><X className="size-[18px]" /></IconButton>
      </div>
      {links.length > 0 && (
        <ul className="mt-2.5 space-y-1.5 text-sm">
          {links.map((e, i) => {
            const other = byId.get(e.source === n.id ? e.target : e.source);
            return other && (
              <li key={i} className="text-foreground/80">
                <span className="text-subtle-foreground">↔</span> <b className="font-semibold text-foreground">{other.label}</b>
                {e.kind && <span className="text-muted-foreground"> — {KIND_TEXT[e.kind] ?? e.kind}</span>}
              </li>
            );
          })}
        </ul>
      )}
      <div className="mt-3.5 flex flex-wrap gap-2">
        {n.type === "save" && <Button asChild size="sm"><Link to={`/reels/${n.ref}`}>Open<ArrowUpRight /></Link></Button>}
        {n.type === "node" && <Button asChild size="sm"><Link to={`/nodes/${n.ref}`}>Open research<ArrowUpRight /></Link></Button>}
        {n.type === "name" && <Button asChild size="sm"><Link to={`/search?q=${encodeURIComponent(n.label)}`}>Search for it</Link></Button>}
        {n.type !== "name" && <Button size="sm" variant="secondary" onClick={() => onFocus(`${n.type === "save" ? "reel" : "node"}:${n.ref}`)}>Its neighbourhood</Button>}
        {n.type === "save" && <Button asChild size="sm" variant="ghost"><Link to={`/ask?q=${encodeURIComponent(`What connects to “${n.label}” in my library?`)}`}>Ask about it</Link></Button>}
      </div>
    </section>
  );
}
