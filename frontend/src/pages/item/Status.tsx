import { Link } from "react-router-dom";
import { ChevronRight, Info, RotateCw, TriangleAlert } from "lucide-react";
import { STEP_LABEL, STEPS } from "../../components/kit";
import { ModelProgress, NotifyWhenReady, useModelStatus } from "../../components/getting-ready";
import { modelsPending } from "../../lib/models";
import { Button } from "../../components/ui/button";
import type { ReelCard } from "../../lib/api";
import { failedBody, rawError } from "../../lib/item";
import { cn } from "../../lib/utils";
import { errorAction, ERROR_TITLE } from "../../lib/ux";

/** Queued / processing: a coral progress rail (the one coral thing here) with the current step named in plain ink,
 *  and a promise it'll finish without you. Same steps and wording as the list's StatusLine. */
export function Processing({ r }: { r: ReelCard }) {
  const models = useModelStatus();
  const idx = r.status === "queued" ? -1 : Math.max(0, STEPS.indexOf((r.current_step || "fetch") as (typeof STEPS)[number]));
  const queued = r.status === "queued";
  const now = queued ? "Waiting its turn" : `${STEP_LABEL[r.current_step || ""] || "Processing"}…`;
  // First run: the worker is still downloading its models, which this save waits for. Say that, not "Fetching… 1/8".
  if (modelsPending(models)) return (
    <>
      <ModelProgress status={models} className="mt-6"
        note="This happens once, on the first run. Your save waits for the models, then carries on by itself. You can leave this page." />
      <NotifyWhenReady className="mt-3" />
    </>
  );
  return (
    <>
      <section role="status" aria-live="polite" className="mt-6 rounded-2xl bg-card p-4 shadow-card ring-1 ring-border dark:ring-transparent">
        <div className="flex items-baseline justify-between gap-3">
          <span className={cn("font-display text-heading font-semibold", queued ? "text-muted-foreground" : "text-foreground")}>{now}</span>
          <span className="text-meta font-semibold text-subtle-foreground tabular">{idx + 1}/{STEPS.length}</span>
        </div>
        <div className="mt-3 grid grid-cols-8 gap-1" aria-hidden>
          {STEPS.map((s, i) => (
            <i key={s} className={cn("h-1.5 rounded-full bg-muted transition-colors duration-300",
              i < idx && "bg-primary", i === idx && "animate-blink bg-primary")} />
          ))}
        </div>
        <p className="mt-3 text-sm text-muted-foreground">
          It'll be understood and filed for you — key points, topics and connections land here on their own. You can leave this page.
        </p>
      </section>
      <NotifyWhenReady className="mt-3" />
    </>
  );
}

/** Failed: what went wrong in one plain line, the one thing that fixes it, and the raw text behind "Details". */
export function Failed({ r, onRetry, onDelete }: { r: ReelCard; onRetry: () => void; onDelete: () => void }) {
  const fix = errorAction(r.error_code);
  const igTip = r.kind === "instagram" && (r.error_code === "ig_login" || r.error_code === "gone");
  const raw = rawError(r.error);
  // Ink, not coral, on the tinted panel: two warm reds side by side clash. Retry is secondary when there's a better fix.
  const retryVariant = fix?.to || fix?.action === "delete" ? "secondary" : "ink";
  return (
    <section role="alert" className="mt-6 rounded-2xl bg-destructive/8 p-4">
      <div className="flex items-start gap-3">
        <TriangleAlert className="mt-0.5 size-5 flex-none text-destructive" strokeWidth={2} />
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-heading font-semibold text-destructive">{ERROR_TITLE[r.error_code || ""] || "Couldn't process this save"}</h2>
          <p className="mt-1 text-sm text-foreground/80 text-pretty">{failedBody(r.error_code)}</p>
          {igTip && (
            <p className="mt-2 text-sm text-foreground/75 text-pretty">
              Tip: record your screen while the reel plays, then share the recording to Scrollback — it'll be understood the same way.
            </p>
          )}
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-2 pl-8">
        {fix?.to && <Button asChild size="sm" variant="ink"><Link to={fix.to}>{fix.label}</Link></Button>}
        {fix?.action === "delete" && <Button size="sm" variant="destructive" onClick={onDelete}>Delete it</Button>}
        <Button size="sm" variant={retryVariant} onClick={onRetry}><RotateCw />Retry</Button>
      </div>
      {raw && (
        <details className="group mt-3 pl-8">
          <summary className="relative inline-flex min-h-11 cursor-pointer list-none items-center gap-1 text-meta font-semibold text-muted-foreground select-none hover:text-foreground [&::-webkit-details-marker]:hidden">
            <ChevronRight className="size-3.5 transition-transform duration-200 group-open:rotate-90" />Details
          </summary>
          <p className="pb-1 font-mono text-[12.5px] leading-[19px] break-words text-foreground/70">{raw}</p>
        </details>
      )}
    </section>
  );
}

/** Ready, but Instagram held back the video: say what's missing and how to get it. */
export function Partial({ onRetry }: { onRetry: () => void }) {
  return (
    <section className="mt-6 rounded-2xl bg-muted p-4">
      <div className="flex items-start gap-3">
        <Info className="mt-0.5 size-5 flex-none text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-base leading-[22px] font-semibold">Saved from the caption and cover only</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Instagram wouldn't let the video download, so speech and on-screen text are missing. Update cookies and try again,
            or share a screen recording of the reel.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="ink" onClick={onRetry}><RotateCw />Try the full download</Button>
            <Button size="sm" variant="outline" asChild><Link to="/settings#instagram">Update cookies</Link></Button>
          </div>
        </div>
      </div>
    </section>
  );
}

/** A quick-imported save (Import › Quick): its text is searchable, but the AI hasn't written notes yet. */
export function QuickImported({ onUnderstand, canEdit }: { onUnderstand: () => void; canEdit: boolean }) {
  return (
    <section className="mt-6 rounded-2xl bg-muted p-4">
      <div className="flex items-start gap-3">
        <Info className="mt-0.5 size-5 flex-none text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-base leading-[22px] font-semibold">Imported quickly — no notes yet</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Its text is in search already. Understanding it writes the summary, key points and Recall questions, and
            connects it to the rest of your library.
          </p>
          {canEdit && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Button size="sm" variant="ink" onClick={onUnderstand}>Understand this</Button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
