import { Link, useParams } from "react-router-dom";
import { Network } from "lucide-react";
import { chipVariants, ChipRow, ErrorState, ItemRow, List, SectionLabel, SkeletonRows, TopBar, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

/** One theme: what it's about, its sub-themes, and every save in it. */
export default function ThemePage() {
  const id = Number(useParams().id);
  const q = useApi(["theme", id], () => api.theme(id));
  const d = q.data;
  if (q.isPending) return <><TopBar back /><SkeletonRows /></>;
  if (!d) return <><TopBar back /><ErrorState error={q.error} onRetry={() => q.refetch()} notFound={{ title: "Theme not found", body: "Themes are regrouped as your library grows." }} /></>;
  return (
    <>
      <TopBar back />
      <header className="animate-rise">
        <div className="eyebrow tabular">{d.parent ? <>Part of <Link to={`/themes/${d.parent.id}`} className="hover:underline">{d.parent.name}</Link> · </> : "Theme · "}{d.items.length} saves</div>
        <h1 className="mt-1 font-display text-[28px] leading-[32px] font-semibold tracking-[-0.03em] text-balance">{d.name}</h1>
        {d.description && <p className="mt-2 text-[16px] leading-6 text-foreground/80 text-pretty">{d.description}</p>}
        <div className="mt-3.5 flex gap-2">
          <Button asChild size="sm" variant="secondary"><Link to={`/graph?theme=${d.parent?.id ?? d.id}`}><Network />On the graph</Link></Button>
          <Button asChild size="sm" variant="ghost"><Link to={`/ask?q=${encodeURIComponent(`What do my saves about “${d.name}” add up to?`)}`}>Ask about it</Link></Button>
        </div>
      </header>
      {d.subthemes.length > 0 && <>
        <SectionLabel count={d.subthemes.length}>Within it</SectionLabel>
        <ChipRow>{d.subthemes.map((s) => (
          <Link key={s.id} to={`/themes/${s.id}`} className={chipVariants()}>{s.name}<span className="tabular opacity-60">{s.count}</span></Link>
        ))}</ChipRow>
      </>}
      <SectionLabel count={d.items.length}>Saves</SectionLabel>
      <List className="-mt-1">{d.items.map((r) => <ItemRow key={r.id} r={r} />)}</List>
      <div className="h-10" />
    </>
  );
}
