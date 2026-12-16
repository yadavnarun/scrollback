/**
 * The worker's model download (GET /api/stats → `models`, written by backend/app/model_warmup.py), in words.
 * A fresh install downloads ~3 GB of models once; until then saves wait, so the app says so plainly.
 */
export type ModelState = "checking" | "downloading" | "paused" | "failed" | "ready";
export type ModelStatus = {
  state: ModelState; total_bytes: number; done_bytes: number; eta_s: number | null; current: string | null;
  retry_at?: number | null;
  models: { key: string; label: string; state: string; size: number; done: number; error?: string | null }[];
};

const GB = 1e9;

/** "2.1 / 6.0 GB" (one decimal, the total's unit); MB below a gigabyte. */
export function sizeText(done: number, total: number): string {
  if (total < GB) return `${Math.round(done / 1e6)} / ${Math.round(total / 1e6)} MB`;
  return `${(done / GB).toFixed(1)} / ${(total / GB).toFixed(1)} GB`;
}

/** "~6 min left", "under a minute left", "~1 h 10 min left"; null when there's no rate yet. */
export function etaText(s: number | null | undefined): string | null {
  if (s == null || !isFinite(s) || s < 0) return null;
  if (s < 60) return "under a minute left";
  const min = Math.round(s / 60);
  if (min < 60) return `~${min} min left`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `~${h} h ${m} min left` : `~${h} h left`;
}

/** Still getting ready: not done, and something left to download. A worker restart re-checks models that are all on
 *  disk already: that isn't news, so it stays quiet. No status (an older worker) is quiet too. */
export function modelsPending(m: ModelStatus | null | undefined): m is ModelStatus {
  return !!m && m.state !== "ready" && m.total_bytes > 0 && m.done_bytes < m.total_bytes;
}

/** Percent done, 0–100. */
export function modelPercent(m: ModelStatus): number {
  return m.total_bytes ? Math.min(100, Math.max(0, Math.round((m.done_bytes / m.total_bytes) * 100))) : 0;
}

/** Title + one line for the "Getting ready" panel; null when the models are ready. */
export function modelCopy(m: ModelStatus | null | undefined, server = "your server"): { title: string; line: string } | null {
  if (!modelsPending(m)) return null;
  const size = sizeText(m.done_bytes, m.total_bytes);
  if (m.state === "paused") return { title: "Model download paused", line: `${size} so far. It picks up again when the worker on ${server} is running.` };
  if (m.state === "failed") return { title: "Couldn't download the models", line: `${size} so far. ${m.retry_at ? "Trying again in a few minutes." : `Check that ${server} is online, then restart it.`}` };
  const eta = etaText(m.eta_s);
  return { title: "Getting ready", line: `Downloading models: ${size}${eta ? `, ${eta}` : ""}` };
}
