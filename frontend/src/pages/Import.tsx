/** Import many: paste links or upload an export (bookmarks, Pocket, Raindrop, Readwise, Instagram, YouTube), see what's
 *  new and what it will cost, then queue it behind your everyday shares. Below: every import's progress. */
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { FileUp, Pause, Play, Sparkles, X } from "lucide-react";
import { Aside, Chip, ErrorState, SectionLabel, toast, TopBar } from "@/components/kit";
import { confirmDialog } from "@/components/confirm";
import { useMe, VaultPicker } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { errorText, useApi } from "@/lib/query";
import {
  about, estimateLine, IMPORT_ACCEPT, importsApi, isActive, kindBreakdown, previewHeadline, progressLine, progressPercent,
  skippedLine, STATUS_LABEL, type ImportPreview, type ImportProgress,
} from "@/lib/imports";
import { kindLabel } from "@/lib/share";
import { timeAgo } from "@/lib/util";
import { cn } from "@/lib/utils";
import { defaultVaults, loadLastVaults } from "@/lib/vaults";

export const DOCS = "https://github.com/yadavnarun/scrollback/blob/main/docs/importing.md";
const KEY = ["imports", { scope: "all" }];

export default function ImportPage() {
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const list = useApi(KEY, () => importsApi.list(), {
    refetchInterval: (q) => (q.state.data?.imports.some(isActive) ? 4000 : false),
  });
  return (
    <>
      <TopBar back title="Import many" />
      <p className="mt-2 max-w-[56ch] font-serif text-reading text-muted-foreground text-pretty">
        Bring in what you've already saved elsewhere — Instagram saved posts, YouTube playlists, browser bookmarks,
        Pocket, Raindrop or Readwise. Search, Ask, connections and themes get good once there are a few hundred saves.
      </p>
      {preview
        ? <PreviewPanel p={preview} onDone={() => { setPreview(null); list.refetch(); }} />
        : <Finder onFound={setPreview} maxMb={list.data?.max_upload_mb ?? 20} />}

      {list.error && !list.data ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : null}
      {list.data && list.data.imports.length > 0 && (
        <section aria-label="Your imports">
          <SectionLabel count={list.data.imports.length}>Your imports</SectionLabel>
          <div className="space-y-3">
            {list.data.imports.map((imp) => <ImportCard key={imp.id} imp={imp} onChange={() => list.refetch()} />)}
          </div>
        </section>
      )}
    </>
  );
}

/* ---------- step 1: what to import ---------- */

function Finder({ onFound, maxMb }: { onFound: (p: ImportPreview) => void; maxMb: number }) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  async function find(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim() && !file) { setError("Paste some links, or choose an export file."); return; }
    if (file && file.size > maxMb * 1024 * 1024) { setError(`That file is over ${maxMb} MB. Export only the part you need and try again.`); return; }
    setBusy(true); setError(null);
    try { onFound(await importsApi.preview({ text, file })); }
    catch (err) { setError(errorText(err) ?? "Couldn't read that"); }
    finally { setBusy(false); }
  }

  return (
    <form onSubmit={find} className="mt-7" aria-labelledby="import-what">
      <h2 id="import-what" className="font-display text-heading font-semibold">What to import</h2>
      <label htmlFor="import-text" className="mt-4 mb-2 block text-sm font-semibold">Paste links, or a YouTube playlist link</label>
      <Textarea id="import-text" rows={5} value={text} onChange={(e) => { setText(e.target.value); setError(null); }}
        placeholder={"https://www.instagram.com/reel/…\nhttps://www.youtube.com/playlist?list=…\nOne per line, or any text with links in it"}
        className="font-mono text-[13.5px] leading-5" aria-describedby={error ? "import-err" : undefined} />
      <input ref={input} type="file" accept={IMPORT_ACCEPT} hidden
        onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = ""; setError(null); }} />
      <button type="button" onClick={() => input.current?.click()}
        className="mt-3 flex w-full items-center gap-3.5 rounded-2xl border border-dashed border-foreground/20 p-4 text-left press hover:bg-muted/60 active:bg-muted">
        <span className="grid size-11 flex-none place-items-center rounded-xl bg-t-mint/16 text-[color-mix(in_oklab,var(--t-mint)_58%,var(--foreground))]"><FileUp className="size-[22px]" /></span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold">{file ? file.name : "Choose an export file"}</span>
          <span className="block text-meta text-muted-foreground">
            {file ? `${Math.max(1, Math.round(file.size / 1024)).toLocaleString()} KB · tap to change` : `Bookmarks .html, Pocket/Raindrop/Readwise .csv, Instagram saved_posts.json, Takeout .csv or a .zip — up to ${maxMb} MB`}
          </span>
        </span>
        {file && <span role="button" tabIndex={0} aria-label="Remove file" className="grid size-9 place-items-center rounded-full hover:bg-muted"
          onClick={(e) => { e.stopPropagation(); setFile(null); }} onKeyDown={(e) => { if (e.key === "Enter") { e.stopPropagation(); setFile(null); } }}><X className="size-4" /></span>}
      </button>
      {error && <p id="import-err" role="alert" className="mt-3 text-sm font-medium text-destructive">{error}</p>}
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <Button disabled={busy || (!text.trim() && !file)}>{busy ? "Looking for links…" : "Find links"}</Button>
        <a href={DOCS} target="_blank" rel="noreferrer" className="text-sm font-semibold text-muted-foreground underline underline-offset-2 hover:text-foreground">
          How to export from each app
        </a>
      </div>
      <Aside className="mt-6">
        Nothing is saved yet: you'll see what was found, what's new and what it costs, then choose. Links you already have are
        skipped. New shares always go ahead of an import.
      </Aside>
    </form>
  );
}

/* ---------- step 2: preview and choose ---------- */

function PreviewPanel({ p, onDone }: { p: ImportPreview; onDone: () => void }) {
  const me = useMe();
  const vaults = me.data?.vaults;
  const kinds = Object.entries(p.by_kind).filter(([, c]) => c.new > 0).sort((a, b) => b[1].new - a[1].new);
  const [off, setOff] = useState<string[]>([]);
  const [mode, setMode] = useState<"full" | "quick">("full");
  const [picked, setPicked] = useState<number[] | null>(null);
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  const into = picked ?? defaultVaults(vaults, { last: loadLastVaults(), personalId: me.data?.personal_vault_id });
  const chosen = kinds.filter(([k]) => !off.includes(k));
  const newCount = Math.min(p.cap, chosen.reduce((s, [, c]) => s + c.new, 0));
  const scale = p.estimate.saves ? newCount / p.estimate.saves : 0; // the estimate covers every kind; scale to the chosen ones
  const est = { ...p.estimate, saves: newCount, full: Math.round(p.estimate.full * scale), without_research: Math.round(p.estimate.without_research * scale) };
  const existing = p.have + p.server;

  async function go() {
    setBusy(true);
    try {
      // every kind found, minus the ones switched off (kinds with nothing new still put existing saves in the vault)
      const wanted = Object.keys(p.by_kind).filter((k) => !off.includes(k));
      const r = await importsApi.start(p.id, { kinds: wanted, vaults: vaults && vaults.length > 1 ? into : undefined, mode });
      toast(r.imported ? `Queued ${r.imported.toLocaleString()} — they'll fill in over the next while` : "Nothing new to queue");
      qc.invalidateQueries({ queryKey: ["me"] });
      onDone();
    } catch (e) { toast(errorText(e) ?? "Couldn't start the import"); setBusy(false); }
  }

  return (
    <section className="mt-7 animate-rise" aria-labelledby="import-found">
      <div className="eyebrow mb-1.5">{p.source_label}{p.filename ? ` · ${p.filename}` : ""}</div>
      <h2 id="import-found" className="font-display text-heading font-semibold text-balance">{previewHeadline(p)}</h2>
      {p.new > 0 && <p className="mt-1 text-sm text-muted-foreground">{kindBreakdown(p.by_kind)}</p>}
      {skippedLine(p.skipped) && <p className="mt-1 text-meta text-subtle-foreground">{skippedLine(p.skipped)}</p>}
      {p.truncated && <p className="mt-1 text-meta text-subtle-foreground">That had more links than one import reads; the first ones were taken.</p>}

      {p.new === 0 ? (
        <>
          <Aside className="mt-5">{existing ? "Everything here is already in your library." : "There's nothing here Scrollback can save."}{existing > 0 && " Importing puts them in the vault you choose, with nothing to process."}</Aside>
          <div className="mt-5 flex gap-2">
            <Button variant="ghost" onClick={onDone}>Back</Button>
            {existing > 0 && <Button variant="secondary" disabled={busy} onClick={go}>Add them to the vault</Button>}
          </div>
        </>
      ) : <>
        <div role="group" aria-label="Kinds to import" className="mt-5">
          <div className="mb-2 text-meta font-semibold text-muted-foreground">Import</div>
          <div className="flex flex-wrap gap-2">
            {kinds.map(([k, c]) => {
              const on = !off.includes(k);
              return (
                <Chip key={k} pressed={on} disabled={busy}
                  onClick={() => setOff((o) => on ? (chosen.length > 1 ? [...o, k] : o) : o.filter((x) => x !== k))}>
                  {kindLabel(k)} <span className="tabular opacity-70">{c.new.toLocaleString()}</span>
                </Chip>
              );
            })}
          </div>
        </div>
        <VaultPicker className="mt-5" vaults={vaults} value={into} onChange={setPicked} disabled={busy} label="Into" />

        <div role="radiogroup" aria-label="How much to do now" className="mt-6 space-y-2">
          <ModeOption on={mode === "full"} onPick={() => setMode("full")} title="Understand everything"
            body={<>{estimateLine(est)} Each save gets notes, key points, Recall questions and connections.</>} />
          <ModeOption on={mode === "quick"} onPick={() => setMode("quick")} title="Quick import — search first"
            body={<>No AI calls now: each save is downloaded and indexed (title, text, captions), so search works within minutes. Understand them later, all at once or one by one when you open them.</>} />
        </div>
        {p.over_cap > 0 && (
          <Aside className="mt-4">
            One import queues at most <b>{p.cap.toLocaleString()}</b> new saves; <b>{p.over_cap.toLocaleString()}</b> will be left out. Import the same file again
            once these are done — what's already saved is skipped, so it picks up the rest.
          </Aside>
        )}
        <div className="mt-6 flex flex-wrap gap-2">
          <Button variant="ghost" onClick={onDone} disabled={busy}>Cancel</Button>
          <Button onClick={go} disabled={busy || newCount === 0}>
            {busy ? "Queuing…" : `Import ${newCount.toLocaleString()}${mode === "quick" ? " quickly" : ""}`}
          </Button>
        </div>
        {mode === "full" && newCount > 50 && (
          <p className="mt-3 text-meta text-subtle-foreground">At a few saves a minute, {newCount.toLocaleString()} take a while — they run in the background, behind anything you share.</p>
        )}
      </>}
    </section>
  );
}

function ModeOption({ on, onPick, title, body }: { on: boolean; onPick: () => void; title: string; body: React.ReactNode }) {
  return (
    <button type="button" role="radio" aria-checked={on} onClick={onPick}
      className={cn("flex w-full gap-3 rounded-2xl p-4 text-left press ring-1",
        on ? "bg-card ring-foreground/70 shadow-card" : "ring-border hover:bg-muted/50")}>
      <span aria-hidden className={cn("mt-1 grid size-[18px] flex-none place-items-center rounded-full border-2",
        on ? "border-foreground" : "border-foreground/30")}>{on && <i className="size-2 rounded-full bg-foreground" />}</span>
      <span className="min-w-0">
        <span className="block font-semibold">{title}</span>
        <span className="mt-0.5 block text-sm leading-5 text-muted-foreground text-pretty">{body}</span>
      </span>
    </button>
  );
}

/* ---------- progress ---------- */

function ImportCard({ imp, onChange }: { imp: ImportProgress; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const active = imp.status === "running" || imp.status === "paused";
  const left = imp.waiting;

  async function run(fn: () => Promise<unknown>, msg?: string) {
    setBusy(true);
    try { await fn(); if (msg) toast(msg); onChange(); }
    catch (e) { toast(errorText(e) ?? "Something went wrong"); }
    finally { setBusy(false); }
  }
  async function cancel() {
    const ok = await confirmDialog({
      title: `Cancel the ${left.toLocaleString()} waiting?`,
      body: "Saves that haven't started yet are removed. Everything already imported stays.",
      confirm: "Cancel them", cancel: "Keep importing", danger: true,
    });
    if (ok) run(() => importsApi.cancel(imp.id), "Import cancelled");
  }

  return (
    <article className="rounded-2xl bg-card p-4 shadow-card ring-1 ring-border dark:ring-transparent" aria-label={`${imp.source_label} import`}>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="min-w-0 truncate font-semibold">{imp.source_label}{imp.filename ? <span className="font-normal text-muted-foreground"> · {imp.filename}</span> : null}</h3>
        <span className={cn("flex-none text-meta font-semibold", imp.status === "running" ? "text-foreground" : "text-subtle-foreground")}>
          {STATUS_LABEL[imp.status]}{imp.mode === "quick" ? " · quick" : ""}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground tabular" role="status" aria-live="polite">{progressLine(imp)}</p>
      {imp.imported > 0 && <Progress value={progressPercent(imp)} className="mt-3 h-1.5 bg-muted" aria-label="Import progress" />}
      <p className="mt-2 text-meta text-subtle-foreground">
        {[imp.started_at && `Started ${timeAgo(imp.started_at)}`, imp.added > 0 && `${imp.added.toLocaleString()} already on this server added`,
          imp.already > 0 && `${imp.already.toLocaleString()} already in your library`, imp.cancelled > 0 && `${imp.cancelled.toLocaleString()} cancelled`,
          imp.over_cap > 0 && `${imp.over_cap.toLocaleString()} over the limit (import again for the rest)`].filter(Boolean).join(" · ")}
      </p>
      {(active || imp.quick_ready > 0 || imp.failed > 0) && (
        <div className="mt-3 flex flex-wrap gap-2">
          {imp.status === "running" && left > 0 && <Button size="sm" variant="secondary" disabled={busy} onClick={() => run(() => importsApi.pause(imp.id), "Paused")}><Pause />Pause</Button>}
          {imp.status === "paused" && <Button size="sm" variant="secondary" disabled={busy} onClick={() => run(() => importsApi.resume(imp.id), "Resumed")}><Play />Resume</Button>}
          {active && left > 0 && <Button size="sm" variant="ghost" disabled={busy} onClick={cancel}><X />Cancel the rest</Button>}
          {imp.quick_ready > 0 && (
            <Button size="sm" variant="ink" disabled={busy}
              onClick={() => run(() => importsApi.understand(imp.id), `Understanding ${imp.quick_ready.toLocaleString()} — ${about(imp.quick_ready * 4)} AI calls or so`)}>
              <Sparkles />Understand these ({imp.quick_ready.toLocaleString()})
            </Button>
          )}
          {imp.failed > 0 && <Button size="sm" variant="outline" asChild><Link to="/list?status=failed">See failed</Link></Button>}
        </div>
      )}
    </article>
  );
}
