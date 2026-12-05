/** Browse → Sources, Creators, Months. Rows, not cards: a glyph tile, a name, a quiet count. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { CalendarDays, Check, Layers, Sparkles, Users } from "lucide-react";
import { at, Chip, ChipRow, Empty, Glyph, List, SectionLabel, useApi } from "@/components/kit";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Creator } from "@/lib/api";
import { kindLabel, sourceLabel } from "@/lib/share";
import { cn } from "@/lib/utils";
import { FilterBox, monthInfo, ROW, RowEnd, Share, TabError } from "./parts";

function RowsSkeleton({ n = 5, round = false }: { n?: number; round?: boolean }) {
  return (
    <List aria-busy="true" aria-label="Loading" className="mt-9">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="flex min-h-16 items-center gap-3.5 px-(--gutter) py-2.5" style={{ opacity: 1 - i * 0.15 }}>
          <Skeleton className={cn("size-10", round ? "rounded-full" : "rounded-[12px]")} />
          <div className="flex-1"><Skeleton className="h-4 w-2/5" /><Skeleton className="mt-2 h-[3px] w-28" /></div>
          <Skeleton className="h-4 w-6" />
        </div>
      ))}
    </List>
  );
}

/* ------------------------------------------------------------------------------------------- */

export function Sources() {
  const s = useApi(["sources"], () => api.sources());
  if (s.isPending) return <RowsSkeleton n={6} />;
  if (s.error && !s.data) return <TabError error={s.error} retry={() => s.refetch()} />;
  const all = s.data ?? [];
  if (!all.length) return <Empty title="Nothing saved yet" icon={<Layers />}>Share a reel, a thread, a page or a PDF to Scrollback and it shows up here by where it came from.</Empty>;
  const max = Math.max(...all.map((x) => x.count), 1);
  return (
    <section aria-labelledby="br-src">
      <SectionLabel count={all.length}><span id="br-src">Where your saves come from</span></SectionLabel>
      <List>
        {all.map((x) => (
          <Link key={x.kind} to={`/list?kind=${x.kind}`} className={cn(ROW, `k-${x.kind}`)}>
            <Glyph kind={x.kind} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{sourceLabel(x.kind)}</span>
              <Share n={x.count} max={max} />
            </span>
            <RowEnd n={x.count} />
          </Link>
        ))}
      </List>
    </section>
  );
}

/* ------------------------------------------------------------------------------------------- */

export function Creators() {
  const c = useApi(["creators"], () => api.creators());
  const [platform, setPlatform] = useState<string | null>(null);
  const [q, setQ] = useState("");
  if (c.isPending) return <RowsSkeleton n={6} round />;
  if (c.error && !c.data) return <TabError error={c.error} retry={() => c.refetch()} />;
  const all = c.data ?? [];
  if (!all.length) return <Empty title="No creators yet" icon={<Users />}>The people and sites behind your saves gather here — follow one to have their new posts saved for you.</Empty>;

  const platforms = [...new Set(all.map((x) => x.platform))];
  const needle = q.trim().toLowerCase().replace(/^@/, "");
  const shown = all.filter((x) => (!platform || x.platform === platform)
    && (!needle || x.handle.toLowerCase().includes(needle) || (x.name ?? "").toLowerCase().includes(needle)));
  const following = shown.filter((x) => x.followed);
  const rest = shown.filter((x) => !x.followed);

  return (
    <section aria-labelledby="br-cr">
      <SectionLabel count={all.length}><span id="br-cr">Creators</span></SectionLabel>
      {all.length > 12 && <div className="mb-2"><FilterBox value={q} onChange={setQ} label="Filter creators" /></div>}
      {platforms.length > 1 && (
        <ChipRow className="mb-2 [mask-image:linear-gradient(to_right,#000_calc(100%-40px),transparent)] md:flex-wrap md:[mask-image:none]">
          <Chip size="sm" pressed={!platform} onClick={() => setPlatform(null)}>All</Chip>
          {platforms.map((p) => (
            <Chip key={p} size="sm" pressed={platform === p} onClick={() => setPlatform(platform === p ? null : p)}>{kindLabel(p)}</Chip>
          ))}
        </ChipRow>
      )}
      {following.length > 0 && <>
        <div className="eyebrow mt-4 mb-1">Following</div>
        <List>{following.map((x) => <CreatorRow key={x.id} c={x} />)}</List>
        {rest.length > 0 && <div className="eyebrow mt-5 mb-1">Everyone else</div>}
      </>}
      <List>{rest.map((x) => <CreatorRow key={x.id} c={x} />)}</List>
      {!shown.length && <Empty title="Nobody by that name" className="py-10">Try part of their handle, without the @.</Empty>}
    </section>
  );
}

function CreatorRow({ c }: { c: Creator }) {
  return (
    <Link to={`/creators/${c.id}`} className={ROW}>
      {/* same avatar as the creator page: their initial on the platform hue, with the platform glyph as a badge */}
      <span className="relative flex-none">
        <span aria-hidden className={cn(`k-${c.platform}`, "grid size-10 place-items-center rounded-full bg-(--kh)/16 font-display text-[1.0625rem] font-bold text-[color-mix(in_oklab,var(--kh)_60%,var(--foreground))] uppercase")}>
          {c.handle.replace(/^r\//, "").replace(/^@/, "").slice(0, 1)}
        </span>
        <Glyph kind={c.platform} round className="absolute -right-1 -bottom-1 size-[18px] bg-card shadow-card ring-2 ring-background [&_svg]:size-[11px]" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5">
          <span className="truncate font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{at(c.handle, c.platform)}</span>
          {c.followed && <Check aria-label="Following" className="size-4 flex-none text-success" strokeWidth={2.25} />}
        </span>
        <span className="block truncate text-meta font-medium text-muted-foreground">
          {c.name && c.name !== c.handle ? c.name : kindLabel(c.platform)}
        </span>
      </span>
      <RowEnd n={c.count} />
    </Link>
  );
}

/* ------------------------------------------------------------------------------------------- */

export function Months() {
  const m = useApi(["timeline"], () => api.timeline());
  if (m.isPending) return <RowsSkeleton n={4} />;
  if (m.error && !m.data) return <TabError error={m.error} retry={() => m.refetch()} />;
  const all = (m.data ?? []).map((x) => ({ ...x, ...monthInfo(x.month) }));
  const max = Math.max(...all.map((x) => x.count), 1);
  const years = [...new Set(all.map((x) => x.year))];
  const thisYear = new Date().getFullYear();

  return (
    <>
      <Link to="/digest" className="group mt-9 flex items-center gap-3.5 rounded-2xl border border-border bg-card px-4 py-3.5 shadow-card press dark:border-transparent">
        <span aria-hidden className="grid size-10 flex-none place-items-center rounded-[12px] bg-foreground text-background"><Sparkles className="size-[19px]" strokeWidth={1.75} /></span>
        <span className="min-w-0 flex-1">
          <span className="block font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">Weekly digests</span>
          <span className="block text-meta text-muted-foreground">Each week boiled down to a few big ideas, with links back.</span>
        </span>
        <RowEnd />
      </Link>
      {!all.length && <Empty title="No months yet" icon={<CalendarDays />}>Your saves line up here month by month.</Empty>}
      {years.map((y) => (
        <section key={y} aria-label={String(y)}>
          <SectionLabel>{y === thisYear ? `This year · ${y}` : String(y)}</SectionLabel>
          <List>
            {all.filter((x) => x.year === y).map((x) => (
              <Link key={x.month} to={`/list?from=${x.from}&to=${x.to}&title=${encodeURIComponent(x.label)}`} className={ROW}>
                <span aria-hidden className="grid size-10 flex-none place-items-center rounded-[12px] bg-muted font-display text-[13px] font-bold tracking-[0.02em] text-muted-foreground uppercase">
                  {x.name.slice(0, 3)}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{x.name}</span>
                  <Share n={x.count} max={max} />
                </span>
                <RowEnd n={x.count} />
              </Link>
            ))}
          </List>
        </section>
      ))}
    </>
  );
}
