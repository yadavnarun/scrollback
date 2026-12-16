import { useEffect, useState } from "react";
import { BellRing, Download } from "lucide-react";
import { api } from "@/lib/api";
import { serverName } from "@/lib/deployment";
import { modelCopy, modelPercent, modelsPending, type ModelStatus } from "@/lib/models";
import { currentSubscription, enablePush, pushSupported } from "@/lib/push";
import { useApi } from "@/lib/query";
import { cn } from "@/lib/utils";
import { errorText, toast } from "./kit";
import { Button } from "./ui/button";
import { Progress } from "./ui/progress";

/** The worker's first-run model download, from /api/stats (shared with useHealth); polled faster while it runs. */
export function useModelStatus(): ModelStatus | null {
  const s = useApi(["stats"], () => api.stats(), {
    retry: false, staleTime: 3_000,
    refetchInterval: (q) => (modelsPending(q.state.data?.models) ? 5_000 : 10_000),
  });
  return s.data?.models ?? null;
}

/** Download progress in one card ("Getting ready · Downloading models: 2.1 / 6.0 GB, ~6 min left"); nothing once
 *  the models are in. `note` is the line under it (what this means for the reader). */
export function ModelProgress({ status, note, className }: { status: ModelStatus | null; note?: string; className?: string }) {
  const copy = modelCopy(status, serverName());
  if (!copy || !status) return null;
  const stuck = status.state === "paused" || status.state === "failed";
  return (
    <section role="status" aria-live="polite" className={cn("rounded-2xl bg-card p-4 shadow-card ring-1 ring-border dark:ring-transparent", className)}>
      <div className="flex items-start gap-3">
        <Download className={cn("mt-0.5 size-5 flex-none", stuck ? "text-t-tangerine" : "text-muted-foreground")} aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-heading font-semibold">{copy.title}</h2>
          <p className="mt-0.5 text-sm text-foreground/80 tabular">{copy.line}</p>
        </div>
      </div>
      <Progress value={modelPercent(status)} aria-label="Model download" className="mt-3 h-1.5 bg-muted" />
      {note && <p className="mt-3 text-sm text-muted-foreground text-pretty">{note}</p>}
    </section>
  );
}

const NOTIFY_KEY = "scrollback.notify-ready-dismissed.v1";

function dismissed(): boolean {
  try { return !!localStorage.getItem(NOTIFY_KEY); } catch { return true; }
}

/** Right after a save: offer a notification when it's ready (the worker sends one for every finished save). Shown
 *  only where notifications can work (HTTPS, a browser that has them), not yet on, and not waved away before. */
export function NotifyWhenReady({ className }: { className?: string }) {
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    if (!pushSupported() || Notification.permission === "denied" || dismissed()) return;
    currentSubscription().then((x) => live && setShow(!x)).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!show) return null;
  const dismiss = () => { try { localStorage.setItem(NOTIFY_KEY, String(Date.now())); } catch { /* private mode */ } setShow(false); };
  return (
    <div className={cn("rounded-2xl bg-muted px-4 py-3.5", className)}>
      <div className="flex gap-3">
        <BellRing className="mt-0.5 size-5 flex-none text-primary" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="font-semibold">We'll let you know when it's ready</p>
          <p className="mt-0.5 text-sm text-muted-foreground text-pretty">Get a notification on this device when a save has been understood.</p>
        </div>
      </div>
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={dismiss}>Not now</Button>
        <Button size="sm" variant="ink" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await enablePush(); toast("Notifications on"); setShow(false); }
          catch (e) { toast(errorText(e) ?? "Couldn't turn on notifications"); dismiss(); }
          finally { setBusy(false); }
        }}>Notify me</Button>
      </div>
    </div>
  );
}
