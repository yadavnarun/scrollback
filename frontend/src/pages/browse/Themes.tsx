/** Browse → Topics, first: the themes your library falls into (found from how saves connect, not just their words). */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Network, RefreshCw } from "lucide-react";
import { themeColor } from "@/components/GraphCanvas";
import { errorText, List, SectionLabel, toast, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { api, type ThemeT } from "@/lib/api";
import { ROW, RowEnd } from "./parts";

export function Themes() {
  const qc = useQueryClient();
  const q = useApi(["themes"], () => api.themes(), { refetchInterval: (s) => (s.state.data?.building ? 6000 : false) });
  const [busy, setBusy] = useState(false);
  const all = q.data?.themes ?? [];
  if (!all.length && !q.data?.building) return null;
  const dark = typeof document !== "undefined" && document.documentElement.classList.contains("dark");
  const regroup = async () => {
    setBusy(true);
    try {
      await api.rebuildThemes();
      qc.setQueryData<{ themes: ThemeT[]; building: boolean }>(["themes"], (x) => x && { ...x, building: true });
      q.refetch();
    } catch (e) { toast(errorText(e) ?? "Couldn't start that"); }
    finally { setBusy(false); }
  };
  return (
    <section aria-labelledby="br-themes">
      <SectionLabel count={all.length || undefined}><span id="br-themes">Themes</span></SectionLabel>
      <p className="-mt-1 mb-1 text-sm text-muted-foreground text-pretty">
        What your saves add up to — grouped by how they connect: shared ideas, explained links, the papers and people they mention.
      </p>
      <List>
        {all.map((t, i) => (
          <Link key={t.id} to={`/themes/${t.id}`} className={ROW}>
            <span aria-hidden className="size-3 flex-none rounded-full ml-[14px] mr-[13px]" style={{ background: themeColor(i, dark) }} />
            <span className="min-w-0 flex-1 py-1">
              <span className="block font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{t.name}</span>
              {t.description && <span className="mt-0.5 line-clamp-2 text-sm text-muted-foreground">{t.description}</span>}
              {t.subthemes && t.subthemes.length > 0 && (
                <span className="mt-1 block truncate text-meta font-medium text-subtle-foreground">{t.subthemes.map((s) => s.name).join(" · ")}</span>
              )}
            </span>
            <RowEnd n={t.count} />
          </Link>
        ))}
      </List>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button asChild size="sm" variant="secondary"><Link to="/graph"><Network />See the graph</Link></Button>
        <Button size="sm" variant="ghost" disabled={busy || q.data?.building} onClick={regroup}>
          <RefreshCw className={q.data?.building ? "animate-spin" : undefined} />{q.data?.building ? "Regrouping…" : "Regroup"}
        </Button>
      </div>
    </section>
  );
}
