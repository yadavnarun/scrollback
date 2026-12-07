import { useEffect, useRef, useState } from "react";
import { ScrollbackError, type Client, type SaveResult } from "@/utils/api";
import type { Outcome, QueueDraft, QueueItem, VaultChoice } from "@/utils/queue";
import type { FlushReply, SaveReply } from "@/utils/queue-browser";
import { displayUrl, fileName, fileTypeLabel, isSaveable, saveTarget } from "@/utils/url";
import { editableVaults, joinNames, showPicker, toggleVault, vaultLabel, vaultNames, vaultsForRequest,
  type VaultContext } from "@/utils/vaults";
import { AlertIcon, ArrowIcon, Button, CheckIcon, ClockIcon, GearIcon, Spinner, Wordmark, XIcon } from "@/components/ui";

export type PageInfo = { title: string; url: string; favIconUrl?: string };

/**
 * Where the vault picker gets its data. `load` resolves to `{ ctx: null }` on servers without vaults (no picker, no
 * `vaults` field — exactly the pre-vaults behaviour), to null when the server can't be asked right now (the save then
 * goes to the last-used vaults when it's sent), and rejects only for a wrong token.
 */
export type VaultSource = {
  load: (client: Client) => Promise<{ ctx: VaultContext | null; selection: number[] } | null>;
  remember: (ctx: VaultContext | null, ids: number[]) => Promise<void>;
};

/** The offline queue, run by the background: every save goes through it (see utils/queue.ts). */
export type PopupQueue = {
  save: (draft: QueueDraft) => Promise<SaveReply>;
  sendNow: () => Promise<FlushReply>;
  remove: (id: string) => Promise<void>;
  /** Calls back with the waiting items now and on every change; returns an unsubscribe function. */
  watch: (cb: (items: QueueItem[]) => void) => () => void;
};

type Waiting = Extract<Outcome, { status: "waiting" }> | { status: "waiting"; reason: "slow"; message: string };

type Phase =
  | { name: "loading" }
  | { name: "ready"; error?: string }
  | { name: "saving" }
  | { name: "done"; result: SaveResult }
  | { name: "waiting"; outcome: Waiting };

/** How long the popup waits for the server before showing the form anyway (a sleeping tunnel can hang). */
const LOAD_WAIT_MS = 2500;
/** How long a save may take before the popup says it's continuing in the background. */
const SAVE_WAIT_MS = 12_000;

/** Props instead of globals so the popup can be rendered in a plain page for screenshots/previews. */
export function Popup({ page, getClient, openOptions, vaults, queue }: {
  page: PageInfo; getClient: () => Promise<Client>; openOptions: () => void; vaults?: VaultSource; queue: PopupQueue;
}) {
  const [phase, setPhase] = useState<Phase>({ name: "loading" });
  // Why saves can't upload right now (not connected, token refused…). Saving still works: it waits on this device.
  const [notice, setNotice] = useState<ScrollbackError>();
  const [note, setNote] = useState("");
  const [ctx, setCtx] = useState<VaultContext | null>(null);
  const [vaultsKnown, setVaultsKnown] = useState(false);
  const [selection, setSelection] = useState<number[]>([]);
  const [waiting, setWaiting] = useState<QueueItem[]>([]);
  const noteRef = useRef<HTMLTextAreaElement>(null);
  // A PDF (or other file) open in the tab is saved by its address; the server fetches and reads it.
  const target = saveTarget(page.url);
  const saveable = isSaveable(target);
  const picker = showPicker(ctx);
  const nothingPicked = picker && selection.length === 0;

  useEffect(() => {
    (async () => {
      let client: Client;
      try {
        client = await getClient();
      } catch (e) {
        setNotice(asError(e)); // not connected yet: saving still works, it waits here
        return;
      }
      if (!vaults) return setVaultsKnown(true);
      try {
        const v = await Promise.race([vaults.load(client), sleep(LOAD_WAIT_MS).then(() => null)]);
        if (v) {
          setCtx(v.ctx);
          setSelection(v.selection);
          setVaultsKnown(true);
        }
      } catch (e) {
        setNotice(asError(e));
      }
    })().finally(() => setPhase({ name: "ready" }));
  }, [getClient, vaults]);

  useEffect(() => queue.watch(setWaiting), [queue]);
  useEffect(() => { if (phase.name === "ready") noteRef.current?.focus(); }, [phase.name]);

  async function save() {
    if (phase.name !== "ready" || !saveable || nothingPicked) return;
    setPhase({ name: "saving" });
    // Vaults known: the picked ones (or the server default). Server not answering: the last-used set, at send time.
    const chosen = vaultsKnown ? vaultsForRequest(ctx, selection) : undefined;
    const choice: VaultChoice = vaultsKnown ? chosen ?? null : "last-used";
    if (chosen) await vaults?.remember(ctx, chosen).catch(() => {});
    const draft: QueueDraft = { kind: "link", url: target, note, vaults: choice, title: page.title || undefined };
    let reply: SaveReply | null;
    try {
      reply = await Promise.race([queue.save(draft), sleep(SAVE_WAIT_MS).then(() => null)]);
    } catch {
      reply = null;
    }
    const outcome = reply?.outcome;
    if (!outcome) {
      setPhase({ name: "waiting", outcome: { status: "waiting", reason: "slow", message: "" } });
    } else if (outcome.status === "sent") {
      setPhase({ name: "done", result: outcome.result });
    } else if (outcome.status === "waiting") {
      setPhase({ name: "waiting", outcome });
    } else {
      setPhase({ name: "ready", error: outcome.message });
    }
  }

  return (
    <main className="flex w-[360px] flex-col gap-4 p-4">
      <header className="flex items-center justify-between">
        <Wordmark />
        <button onClick={openOptions} title="Settings" aria-label="Settings"
          className="press -mr-1.5 grid size-9 place-items-center rounded-xl text-muted-foreground hover:bg-muted hover:text-foreground">
          <GearIcon />
        </button>
      </header>

      {phase.name === "loading" && <div className="h-[178px]" />}
      {phase.name === "done" && <Saved result={phase.result} ctx={picker ? ctx : null} />}
      {phase.name === "waiting" && <SavedHere outcome={phase.outcome} openOptions={openOptions} />}
      {(phase.name === "ready" || phase.name === "saving") && (
        <>
          {notice && <Notice error={notice} openOptions={openOptions} />}
          <PageCard page={saveable ? { ...page, url: target } : page} />
          {saveable ? (
            <textarea
              ref={noteRef} value={note} rows={2} disabled={phase.name === "saving"}
              onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); save(); }
              }}
              placeholder="Add a note — why is this worth remembering?"
              className="min-h-[68px] resize-none rounded-xl border border-transparent bg-muted px-3.5 py-2.5 text-[15px] leading-[22px]
                placeholder:text-subtle-foreground focus:border-ring focus:bg-card focus:outline-none"
            />
          ) : (
            <p className="text-meta text-muted-foreground">Only web pages can be saved — open a site first.</p>
          )}
          {saveable && picker && (
            <VaultPicker ctx={ctx} selection={selection} disabled={phase.name === "saving"}
              onToggle={(id) => setSelection((s) => toggleVault(s, id, ctx))} />
          )}
          {phase.name === "ready" && phase.error && <ErrorNote message={phase.error} />}
          <Button onClick={save} disabled={!saveable || nothingPicked || phase.name === "saving"} className="w-full">
            {phase.name === "saving" ? <><Spinner /> Saving…</> : <>Save to Scrollback
              <kbd className="ml-1 rounded-md bg-black/10 px-1.5 py-px font-sans text-[12px] font-semibold">↵</kbd></>}
          </Button>
        </>
      )}
      {phase.name !== "loading" && waiting.length > 0 && <WaitingList items={waiting} queue={queue} openOptions={openOptions} />}
    </main>
  );
}

/** Saved into the queue but not uploaded yet: calm, not an error — nothing is lost. */
function SavedHere({ outcome, openOptions }: { outcome: Waiting; openOptions: () => void }) {
  const blocked = outcome.reason === "auth" || outcome.reason === "setup";
  const sub = {
    offline: "It'll upload when Scrollback is reachable — no need to keep this open.",
    slow: "Scrollback is taking a while; it'll keep uploading in the background.",
    auth: "It'll upload once the access token is fixed in settings.",
    setup: "Connect Scrollback in settings and it'll upload.",
  }[outcome.reason];
  return (
    <section className="flex flex-col items-center gap-4 pt-2 text-center" aria-live="polite">
      <span className="grid size-16 animate-pop place-items-center rounded-[20px] border bg-card text-brand-ink shadow-card">
        <ClockIcon />
      </span>
      <span className="animate-rise [animation-delay:80ms]">
        <h1 className="font-display text-title font-bold">Saved on this device</h1>
        <p className="mt-1 text-[14px] leading-5 text-muted-foreground">{sub}</p>
        {outcome.message && outcome.reason !== "setup" && (
          <p className="mt-1.5 text-meta text-subtle-foreground">{outcome.message}</p>
        )}
      </span>
      <div className="flex w-full animate-rise gap-2 [animation-delay:140ms]">
        {blocked && <Button onClick={openOptions} className="flex-1">Open settings</Button>}
        <Button variant="secondary" onClick={() => window.close()} className={blocked ? "" : "flex-1"}>Done</Button>
      </div>
    </section>
  );
}

/** Saves waiting on this device: what, when, why it hasn't gone yet; remove one, or try them all now. */
function WaitingList({ items, queue, openOptions }: { items: QueueItem[]; queue: PopupQueue; openOptions: () => void }) {
  const [sending, setSending] = useState(false);
  const blocked = items.find((i) => i.blocked)?.blocked;
  return (
    <section aria-labelledby="waiting-label" className="-mx-1 flex flex-col gap-2 border-t pt-3">
      <div className="flex items-center justify-between px-1">
        <h2 id="waiting-label" className="text-meta font-semibold text-muted-foreground">Waiting to upload ({items.length})</h2>
        <button type="button" disabled={sending}
          onClick={() => { setSending(true); queue.sendNow().catch(() => {}).finally(() => setSending(false)); }}
          className="press inline-flex h-7 items-center gap-1.5 rounded-lg px-2 text-meta font-semibold text-brand-ink hover:bg-muted disabled:opacity-60">
          {sending ? <><Spinner /> Sending…</> : "Send now"}
        </button>
      </div>
      {blocked && (
        <p className="px-1 text-meta text-muted-foreground">
          {blocked === "auth" ? "Scrollback didn't accept the access token." : "Scrollback isn't connected yet."}{" "}
          <button onClick={openOptions} className="font-semibold text-brand-ink underline underline-offset-2">Fix in settings</button>
        </p>
      )}
      <ul className="flex max-h-[168px] flex-col gap-1 overflow-y-auto">
        {items.map((i) => (
          <li key={i.id} className="flex items-start gap-2 rounded-xl px-1 py-1.5 hover:bg-muted/60">
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[14px] font-semibold" title={i.url}>{i.title || displayUrl(i.url)}</span>
              <span className="block truncate text-meta text-muted-foreground" title={i.lastError}>
                {i.kind === "image" ? "Image · " : ""}{i.title ? `${displayUrl(i.url)} · ` : ""}{ago(i.createdAt)}
                {i.lastError ? ` · ${i.lastError}` : ""}
              </span>
            </span>
            <button type="button" onClick={() => queue.remove(i.id).catch(() => {})} title="Remove" aria-label={`Remove ${i.title || displayUrl(i.url)}`}
              className="press grid size-7 shrink-0 place-items-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground">
              <XIcon />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Why saves won't upload right now — they're still accepted and wait on this device. */
function Notice({ error, openOptions }: { error: ScrollbackError; openOptions: () => void }) {
  const text = {
    not_configured: "Scrollback isn't connected yet — saves wait on this device until you connect it.",
    no_permission: `${error.message} Saves wait on this device until then.`,
    unauthorized: "Scrollback didn't accept the access token — saves wait on this device until you fix it.",
  }[error.code as "not_configured"] ?? `${error.message} Saves wait on this device.`;
  return (
    <div role="status" className="flex items-start gap-2.5 rounded-xl bg-marker-soft px-3 py-2.5 text-[14px] leading-5">
      <AlertIcon />
      <span className="flex-1">
        {text} <button onClick={openOptions} className="font-semibold underline underline-offset-2">Open settings</button>
      </span>
    </div>
  );
}

function VaultPicker({ ctx, selection, disabled, onToggle }: {
  ctx: VaultContext | null; selection: number[]; disabled: boolean; onToggle: (id: number) => void;
}) {
  return (
    <div role="group" aria-labelledby="vault-picker-label" className="-mt-1 flex flex-col gap-2">
      <span id="vault-picker-label" className="text-meta font-semibold text-muted-foreground">Save to</span>
      <div className="flex flex-wrap gap-1.5">
        {editableVaults(ctx).map((v) => {
          const on = selection.includes(v.id);
          return (
            <button key={v.id} type="button" aria-pressed={on} disabled={disabled} onClick={() => onToggle(v.id)}
              title={v.kind === "shared" && v.member_count ? `${v.name} · ${v.member_count} members` : undefined}
              className={`press inline-flex h-8 max-w-full items-center gap-1 rounded-full border px-3 text-[13px] font-semibold
                focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/40 disabled:opacity-60
                ${on ? "border-primary/45 bg-primary/12 text-brand-ink" : "border-transparent bg-muted text-muted-foreground hover:text-foreground"}`}>
              {on && <CheckIcon />}
              <span className="truncate">{vaultLabel(v)}</span>
            </button>
          );
        })}
      </div>
      {selection.length === 0 && <p className="text-meta text-muted-foreground">Pick at least one vault.</p>}
    </div>
  );
}

function PageCard({ page }: { page: PageInfo }) {
  const [iconOk, setIconOk] = useState(!!page.favIconUrl);
  const host = displayUrl(page.url);
  const file = fileTypeLabel(page.url); // "PDF document": say so, and fall back to the file's name as the title
  return (
    <section className="flex items-start gap-3 rounded-2xl border bg-card p-3 shadow-card">
      <span className="grid size-9 shrink-0 place-items-center overflow-hidden rounded-[10px] bg-muted">
        {iconOk
          ? <img src={page.favIconUrl} alt="" className="size-5" onError={() => setIconOk(false)} />
          : <span className="font-display text-[15px] font-bold text-muted-foreground uppercase">{host.charAt(0) || "?"}</span>}
      </span>
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 font-display text-[15px] leading-5 font-semibold tracking-[-0.01em]">
          {page.title || (file && fileName(page.url)) || host || "Untitled page"}
        </span>
        <span className="mt-0.5 block truncate text-meta text-muted-foreground" title={page.url}>{file ? `${file} · ${host}` : host}</span>
      </span>
    </section>
  );
}

/** The server refused this save for good (unsupported file, invalid address…); it isn't kept. */
function ErrorNote({ message }: { message: string }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-xl bg-destructive/10 px-3 py-2.5 text-[14px] leading-5 text-destructive">
      <AlertIcon />
      <span className="flex-1">Couldn't save this: {message}</span>
    </div>
  );
}

function Saved({ result, ctx }: { result: SaveResult; ctx: VaultContext | null }) {
  const where = result.kind === "following" ? "" : joinNames(vaultNames(ctx, result.vaultIds));
  const added = result.kind === "following" ? "" : joinNames(vaultNames(ctx, result.addedTo));
  const [title, sub] =
    result.kind === "following"
      ? [`Following @${result.handle}`, result.already ? "You already follow them." : "Their new posts will land in Scrollback."]
      : result.kind === "duplicate"
        ? ["Already saved", added ? `You had it already — now also in ${added}.` : "It's in your library from before — nothing lost."]
      : ["Saved.", result.status === "ready" ? "Someone saved it before you — it's ready to read." : "Key points will be ready in a minute or two."];
  const fresh = result.kind === "saved" || (result.kind === "following" && !result.already);
  return (
    <section className="flex flex-col items-center gap-4 pt-2 text-center" aria-live="polite">
      <span className={`relative grid size-16 animate-pop place-items-center rounded-[20px] shadow-card
        ${fresh ? "bg-primary text-primary-foreground" : "border bg-card text-brand-ink"}`}>
        <svg viewBox="0 0 24 24" className="size-8" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
          <path d="M20 6 9 17l-5-5" strokeDasharray="24" className="animate-draw" />
        </svg>
        {fresh && <span className="absolute -top-1 -right-1 size-4 animate-pop rounded-full bg-marker ring-[3px] ring-background [animation-delay:260ms]" />}
      </span>
      <span className="animate-rise [animation-delay:80ms]">
        <h1 className="font-display text-title font-bold">{title}</h1>
        <p className="mt-1 text-[14px] leading-5 text-muted-foreground">{sub}</p>
        {where && <p className="mt-1.5 text-meta font-semibold text-brand-ink">In {where}</p>}
      </span>
      <div className="flex w-full animate-rise gap-2 [animation-delay:140ms]">
        <a href={result.openUrl} target="_blank" rel="noreferrer" onClick={() => setTimeout(() => window.close(), 50)}
          className="press inline-flex h-11 flex-1 items-center justify-center gap-1.5 rounded-xl bg-primary px-4 text-[15px] font-semibold text-primary-foreground hover:brightness-105">
          Open in Scrollback <ArrowIcon />
        </a>
        <Button variant="secondary" onClick={() => window.close()}>Done</Button>
      </div>
    </section>
  );
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function ago(t: number): string {
  const min = Math.round((Date.now() - t) / 60_000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  if (min < 24 * 60) return `${Math.round(min / 60)} h ago`;
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

const asError = (e: unknown) => (e instanceof ScrollbackError ? e : new ScrollbackError("server", "Something went wrong. Try again."));
