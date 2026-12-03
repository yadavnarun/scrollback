import { useState } from "react";
import { Check } from "lucide-react";
import { Sheet, SheetHeading, SheetOption, topicHue, useApi } from "../../components/kit";
import { Skeleton } from "../../components/ui/skeleton";
import { Button } from "../../components/ui/button";
import { api, type ReelDetail } from "../../lib/api";
import { cn } from "../../lib/utils";

export function TopicPicker({ r, onClose, onSaved }: { r: ReelDetail; onClose: () => void; onSaved: (d: ReelDetail) => void }) {
  const all = useApi(["topics"], () => api.topics());
  const [sel, setSel] = useState(new Set(r.topics.map((t) => t.id)));
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Sheet onClose={onClose} label="Edit topics">
      <SheetHeading>Filed under</SheetHeading>
      <p className="-mt-1 mb-2 text-sm text-muted-foreground">Pick every topic this belongs to. Scrollback learns from your picks.</p>
      {all.isPending && <div className="space-y-3 py-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-9 w-full" />)}</div>}
      {all.data?.map((t) => {
        const on = sel.has(t.id);
        return (
          <SheetOption key={t.id} aria-pressed={on} className={`tc-${topicHue(t.name)}`}
            icon={<i aria-hidden className="size-2.5 flex-none rounded-[3px] bg-(--tc)" />}
            trailing={<span className="flex items-center gap-3">
              <span className="text-meta text-subtle-foreground tabular">{t.count}</span>
              <span className={cn("grid size-6 place-items-center rounded-full transition-colors", on ? "bg-foreground text-background" : "shadow-[inset_0_0_0_1.5px_var(--input)]")}>
                {on && <Check className="size-3.5! text-background!" strokeWidth={3} />}
              </span>
            </span>}
            onClick={() => setSel((s) => { const n = new Set(s); if (n.has(t.id)) n.delete(t.id); else n.add(t.id); return n; })}>
            {t.name}
          </SheetOption>
        );
      })}
      {err && <p role="alert" className="mt-2 text-sm text-destructive">{err}</p>}
      <Button size="lg" className="mt-4 w-full" disabled={busy} onClick={async () => {
        setBusy(true);
        try { onSaved(await api.patchReel(r.id, { topic_ids: [...sel] })); } catch (e: any) { setErr(e.message); setBusy(false); }
      }}>{busy ? "Saving…" : "Save"}</Button>
    </Sheet>
  );
}
