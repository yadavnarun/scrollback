/** Browse → Tags: editing techniques from your videos, then every concept tag as a cloud sized by use. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { Hash, Scissors } from "lucide-react";
import { chipVariants, Empty, SectionLabel, useApi } from "@/components/kit";
import { Skeleton } from "@/components/ui/skeleton";
import { browseApi } from "@/lib/browse";
import { cn } from "@/lib/utils";
import { FilterBox, TabError } from "./parts";

export function Techniques() {
  const t = useApi(["techniques"], () => browseApi.techniques());
  const all = t.data ?? [];
  if (!all.length) return null;
  return (
    <section aria-labelledby="br-tech">
      <SectionLabel count={all.length}><span id="br-tech" className="inline-flex items-center gap-1.5"><Scissors className="size-4 text-muted-foreground" />Editing techniques</span></SectionLabel>
      <p className="-mt-1 mb-3 text-meta text-muted-foreground">Spotted in the videos you saved — tap one to see every example.</p>
      <div className="flex flex-wrap gap-2">
        {all.map((x) => (
          <Link key={x.technique} to={`/list?technique=${encodeURIComponent(x.technique)}`}
            className={cn(chipVariants({ tone: "ghost" }), "h-10 text-foreground/85")}>
            {x.technique}{x.count > 1 && <span className="tabular text-[12px] text-subtle-foreground">{x.count}</span>}
          </Link>
        ))}
      </div>
    </section>
  );
}

const SIZE = {
  lg: "font-display text-[1.375rem] leading-7 font-semibold tracking-[-0.02em] text-foreground",
  md: "font-display text-[1.0625rem] font-semibold tracking-[-0.01em] text-foreground",
  sm: "text-[15px] font-medium text-foreground/75",
};

export function Tags() {
  const tags = useApi(["tags"], () => browseApi.tags());
  const [q, setQ] = useState("");
  if (tags.isPending) {
    return (
      <div className="mt-9 flex flex-wrap gap-2.5" aria-busy="true" aria-label="Loading tags">
        {[90, 60, 120, 70, 84, 50, 110, 64, 96, 72].map((w, i) => <Skeleton key={i} className="h-7" style={{ width: w }} />)}
      </div>
    );
  }
  if (tags.error && !tags.data) {
    return <TabError error={tags.error} retry={() => tags.refetch()} />;
  }
  const all = tags.data ?? [];
  if (!all.length) return <Empty title="No tags yet" icon={<Hash />}>Each save gets a few concept tags once it's understood.</Empty>;
  const needle = q.trim().toLowerCase().replace(/^#/, "");
  const list = all.filter((t) => t.tag.includes(needle));
  const top = all[0]?.count ?? 1;
  const tier = (n: number) => (top > 1 && n >= Math.max(3, top * 0.6) ? "lg" : top > 1 && n >= Math.max(2, top * 0.3) ? "md" : "sm");

  return (
    <section aria-labelledby="br-tags">
      <SectionLabel count={all.length}><span id="br-tags">Tags</span></SectionLabel>
      {all.length > 20 && <div className="mb-3"><FilterBox value={q} onChange={setQ} label="Filter tags" icon={<Hash />} /></div>}
      <div className="-mx-2 flex flex-wrap items-baseline gap-x-0.5">
        {list.map((t) => (
          <Link key={t.tag} to={`/list?tag=${encodeURIComponent(t.tag)}&title=${encodeURIComponent("#" + t.tag)}`}
            className={cn("inline-flex min-h-11 items-center rounded-lg px-2 press hover:bg-muted active:bg-muted", SIZE[tier(t.count)])}>
            <span aria-hidden className="mr-px font-sans font-normal text-subtle-foreground">#</span>{t.tag}
            {t.count > 1 && <span className="ml-1 self-start pt-2 font-sans text-[11px] leading-none font-bold tabular text-subtle-foreground"
              aria-label={`, ${t.count}`}>{t.count}</span>}
          </Link>
        ))}
      </div>
      {!list.length && <Empty title="No tag matches" className="py-10">Tags are lower-case words like “pricing” or “j-cut”.</Empty>}
    </section>
  );
}
