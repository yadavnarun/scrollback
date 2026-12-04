import { useEffect, useMemo, useState } from "react";
import { CalendarDays, Sparkles } from "lucide-react";
import { Markdown } from "../components/Markdown";
import { CitationSheet, Empty, ErrorState, errorText, IconButton, isNetworkError, OfflineNote, TopBar, toast, useApi } from "../components/kit";
import { Button } from "../components/ui/button";
import { Skeleton } from "../components/ui/skeleton";
import { api, type Citation } from "../lib/api";
import { liveCitations } from "../lib/markdown";
import { cn } from "../lib/utils";
import { Sources } from "./ask/parts";
import { SEEN_DIGEST, weekLabel } from "./home/week";
import { useScopeLabel } from "../components/vaults";

export default function Digest() {
  const d = useApi(["digests"], () => api.digests()); // per vault: the scope's (the personal vault for "everything")
  const { scope, vault } = useScopeLabel();
  const [peek, setPeek] = useState<Citation | null>(null);
  const [writing, setWriting] = useState(false);
  // A week can cite saves deleted since it was written: show only citations that still lead somewhere, and drop
  // their [n] markers from the text (the server filters too; this also covers older caches and missing ids).
  const weeks = useMemo(() => d.data?.map((w) => ({ ...w, ...liveCitations(w.markdown, w.citations) })), [d.data]);
  useEffect(() => {
    if (weeks?.[0]) try { localStorage.setItem(SEEN_DIGEST, String(weeks[0].id)); } catch { /* private mode */ }
  }, [weeks]);

  async function writeNow() {
    if (writing) return;
    setWriting(true);
    try { await api.runDigest(scope); toast("Writing this week so far. Check back in a minute."); }
    catch (e) { toast(`Couldn't start it. ${errorText(e)}`); }
    finally { setWriting(false); }
  }

  return (
    <>
      <TopBar back title={vault?.kind === "shared" ? `Weeks in ${vault.name}` : "Your weeks"}>
        <IconButton label="Write this week's digest now" disabled={writing} onClick={writeNow}><Sparkles /></IconButton>
      </TopBar>

      {d.isPending && (
        <div className="pt-4" aria-busy="true" aria-label="Loading">
          <Skeleton className="h-3 w-24" /><Skeleton className="mt-3 h-7 w-2/3" />
          {[92, 100, 84, 60].map((w, i) => <Skeleton key={i} className="mt-4 h-4" style={{ width: `${w}%` }} />)}
        </div>
      )}
      {d.error && !weeks && <ErrorState error={d.error} title={isNetworkError(d.error) ? undefined : "Couldn't load your weeks"} onRetry={() => d.refetch()} />}
      {d.error && weeks && <OfflineNote error={d.error} className="mt-2" />}
      {weeks && !weeks.length && (
        <Empty title="No weeks written yet" icon={<CalendarDays />}>
          <p>Every Monday, last week's saves get boiled down to the few big ideas worth keeping. They'll land here.</p>
          <Button variant="secondary" className="mt-4" disabled={writing} onClick={writeNow}><Sparkles />Write this week so far</Button>
        </Empty>
      )}

      {weeks?.map((w, i) => (
        <article key={w.id} className={cn("animate-rise", i === 0 ? "pt-3" : "mt-12 border-t border-border pt-8")}
          style={{ animationDelay: `${Math.min(i, 4) * 40}ms` }} aria-labelledby={`wk-${w.id}`}>
          <div className="eyebrow">{i === 0 ? "Latest week" : "Week of"}</div>
          <h2 id={`wk-${w.id}`} className="mt-1 font-display text-title font-semibold tabular">{weekLabel(w.week_start)}</h2>
          <p className="mt-1 mb-6 text-meta font-medium text-muted-foreground">
            {w.item_count} save{w.item_count === 1 ? "" : "s"}, boiled down{w.citations.length ? ` · ${w.citations.length} cited` : ""}
          </p>
          <Markdown variant="reading" text={w.text} citations={w.citations} onCite={setPeek} />

          {w.citations.length > 0 && <>
            <h3 className="mt-8 eyebrow">Drawn from</h3>
            <Sources citations={w.citations} onCite={setPeek} className="mt-2" />
          </>}
        </article>
      ))}

      {peek && <CitationSheet c={peek} onClose={() => setPeek(null)} />}
    </>
  );
}
