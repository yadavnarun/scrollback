import { useEffect, useState } from "react";
import { Telescope } from "lucide-react";
import { errorText, List, SectionLabel, Spinner, toast } from "../../components/kit";
import { Check, NodeRow } from "../../components/nodes";
import { Button } from "../../components/ui/button";
import { api, type Deeper as DeeperT } from "../../lib/api";

/**
 * "Deeper": the things this save mentions (papers, people, tools, ideas, claims), each looked up on the web and
 * written up with sources; how the sources compare with what the save said; and what was found by going deeper
 * from those. Polls while research runs.
 */
export function Deeper({ reelId, initial, canEdit }: { reelId: number; initial: DeeperT | undefined; canEdit: boolean }) {
  const [d, setD] = useState<DeeperT | undefined>(initial);
  const [busy, setBusy] = useState(false);
  useEffect(() => setD(initial), [initial]);
  const working = d?.status === "queued" || d?.status === "running";
  useEffect(() => {
    if (!working) return;
    const t = setInterval(() => {
      if (document.visibilityState === "visible") api.deeper(reelId).then(setD).catch(() => {});
    }, 5000);
    return () => clearInterval(t);
  }, [working, reelId]);

  if (!d || (d.mode === "off" && !d.nodes.length)) return null;
  const direct = d.nodes.filter((n) => !n.via_node_id);
  const further = d.nodes.filter((n) => n.via_node_id);
  const start = async () => {
    setBusy(true);
    try { setD(await api.researchReel(reelId)); }
    catch (e) { toast(errorText(e) ?? "Couldn't start that"); }
    finally { setBusy(false); }
  };
  const goButton = canEdit && d.mode !== "off" && !working && (
    <Button variant="secondary" size="sm" disabled={busy} onClick={start}>
      <Telescope />{d.nodes.length ? "Look again" : "Go deeper"}
    </Button>
  );

  return (
    <section aria-labelledby="deeper-h">
      <SectionLabel count={d.nodes.length || undefined}><span id="deeper-h">Deeper</span></SectionLabel>
      {!d.nodes.length && (
        <div className="-mt-1 rounded-2xl bg-muted/60 px-4 py-3.5">
          {working ? (
            <p role="status" className="flex items-center gap-2.5 text-sm font-medium text-muted-foreground">
              <Spinner className="size-4" />Looking up what this mentions — papers, people, tools, ideas…
            </p>
          ) : d.status === "failed" ? (
            <p className="text-sm text-muted-foreground">Couldn't finish looking things up{d.error ? ` (${d.error})` : ""}.</p>
          ) : d.status === "done" ? (
            <p className="text-sm text-muted-foreground">Nothing specific here to look up.</p>
          ) : (
            <p className="text-sm text-muted-foreground text-pretty">
              Look up what this mentions on the web — the paper behind a claim, the people, the tools — each written up with sources.
            </p>
          )}
          {goButton && <div className="mt-3">{goButton}</div>}
        </div>
      )}
      {direct.length > 0 && (
        <List className="-mt-1">
          {direct.map((n) => (
            <NodeRow key={n.id} n={n}><Check check={n.check} className="mt-2" /></NodeRow>
          ))}
        </List>
      )}
      {further.length > 0 && <>
        <div className="mt-3 mb-0.5 eyebrow">Found by going deeper</div>
        <List>{further.map((n) => <NodeRow key={n.id} n={n} compact />)}</List>
      </>}
      {d.nodes.length > 0 && (working
        ? <p role="status" className="mt-2 flex items-center gap-2 text-meta font-medium text-muted-foreground"><Spinner className="size-3.5" />Looking for more…</p>
        : goButton && <div className="mt-2">{goButton}</div>)}
    </section>
  );
}
