import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { AlertTriangle, BellRing, Brain, Check, ChevronRight, ClipboardPaste, Smartphone, UserRoundCheck } from "lucide-react";
import { AddSheet, pickLink } from "../components/AddSheet";
import { CollectionPicker } from "../components/CollectionPicker";
import { BottomBar, canGoBack, errorText, Icon, Logo, toast, TopicTag } from "../components/kit";
import { Button } from "../components/ui/button";
import { Textarea } from "../components/ui/textarea";
import { api, ApiError, req, type ReelDetail } from "../lib/api";
import { currentSubscription, enablePush, pushSupported } from "../lib/push";
import { fileKind, filesNoun } from "../lib/files";
import { isUnreachable } from "../lib/outbox";
import { kindLabel, SHARE_CACHE, takeAndUpload } from "../lib/share";
import { isHindi } from "../lib/today";
import { hasNotes, pipelineProgress, topInsights } from "../lib/today-share";
import { extractShareUrl } from "../lib/util";
import { cn } from "../lib/utils";
import { buzz, ERROR_TITLE } from "../lib/ux";
import { useOutbox } from "../state/outbox";
import { markOnboarded } from "./onboarding/state";
import { useQueryClient } from "@tanstack/react-query";
import { useMe, VaultPicker } from "../components/vaults";
import { getScope } from "../lib/scope";
import { defaultVaults, editableVaults, listNames, loadLastVaults, membersApi, rememberVaults, vaultName, vaultsApi, type Me } from "../lib/vaults";
import { ServerName } from "../lib/deployment";

type State =
  | { kind: "empty" }
  | { kind: "following"; id: number; handle: string; platform: string }
  | { kind: "saving" }
  | { kind: "saved"; id: number; duplicate: boolean; retried: boolean; count: number; added: number[] }
  | { kind: "queued"; count: number }
  | { kind: "error"; msg: string };

function guessKind(url: string): string {
  const u = url.toLowerCase();
  // first: a Bluesky handle is a domain name, and could be one the checks below look for
  if (/\b(bsky\.app|main\.bsky\.dev)\/profile\/[^/]+\/post\//.test(u)) return "bluesky";
  if (u.includes("instagram.com") || u.includes("instagr.am")) return "instagram";
  if (u.includes("youtu")) return "youtube";
  if (/\b((www|m|vm|vt)\.)?tiktok\.com\//.test(u)) return "tiktok";
  if (/\b(x|twitter)\.com/.test(u)) return "x";
  if (u.includes("reddit.com") || u.includes("redd.it")) return "reddit";
  if (u.includes("news.ycombinator.com")) return "hn";
  // a link straight to a file (…/paper.pdf, …/episode.mp3): the server fetches and reads it
  try { const k = fileKind({ name: new URL(url).pathname }); if (k === "document" || k === "audio") return k; } catch { /* not a URL */ }
  return "web";
}

function shortUrl(url: string): string {
  if (!url) return "";
  try { const u = new URL(url); return (u.hostname.replace(/^www\./, "") + u.pathname).replace(/\/$/, "").slice(0, 48); } catch { return url.slice(0, 48); }
}

const unreachable = (e: unknown) => !(e instanceof ApiError) || isUnreachable(e.status);
/** The backend says whether this share restarted a failed save (`retried`); older servers only send `previous_status`.
 *  Never infer it from status === "queued": a save that is simply still waiting is not a retry. */
type ShareReply = { duplicate?: boolean; retried?: boolean; previous_status?: string | null };
const wasRetried = (r: ShareReply) => !!r.duplicate && (r.retried ?? r.previous_status === "failed");
const EASE = [0.22, 1, 0.36, 1] as const;
const STEP_DONE: Record<string, string> = {
  fetch: "Fetched", media: "Prepared", visual: "Read the screen", transcribe: "Transcribed", craft: "Studied the edit",
  understand: "Understood", verify: "Double-checked", index: "Filed",
};

export default function Share() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const outbox = useOutbox();
  // the link itself, not the sentence around it ("Watch this https://…")
  const raw = extractShareUrl({ url: params.get("url"), text: params.get("text"), title: params.get("title") });
  const shared = raw ? pickLink(raw) : raw;
  const nFiles = Number(params.get("files") || 0);
  const nothing = !nFiles && !shared;
  const [state, setState] = useState<State>(nothing ? { kind: "empty" } : { kind: "saving" });
  const [note, setNote] = useState("");
  const [noteState, setNoteState] = useState<"" | "saving" | "saved">("");
  const [attempt, setAttempt] = useState(0);
  const [adding, setAdding] = useState(false);
  const [slow, setSlow] = useState(false);
  const started = useRef(-1);
  const [item, setItem] = useState<ReelDetail | null>(null);
  const [steps, setSteps] = useState<string[]>([]);
  const buzzed = useRef(false);
  // what the shared files are (the service worker says: image, video, document, audio, or mixed; older workers: images)
  const filesKind = params.get("fk") ?? "image";
  const kind = nFiles ? (filesKind === "mixed" ? "image" : filesKind) : guessKind(shared);
  const qc = useQueryClient();
  const me = useMe();
  const [vaultBusy, setVaultBusy] = useState(false);

  useEffect(() => {
    if (nothing || started.current === attempt) return;
    started.current = attempt;
    setState({ kind: "saving" });
    setSlow(false);
    const slowT = setTimeout(() => setSlow(true), 4000);
    (async (): Promise<State> => {
      // Which vaults: the shared vault you're looking at in the app, else the set you saved into last time (checked
      // against the vaults you're still in). Offline or an
      // older server: none sent, so it goes to your personal vault.
      const who = await qc.fetchQuery<Me>({ queryKey: ["me"], queryFn: () => membersApi.me(), staleTime: 60_000 }).catch(() => null);
      const vaults = who && who.vaults.length > 1 ? defaultVaults(who.vaults, { last: loadLastVaults(), scope: getScope(), personalId: who.personal_vault_id }) : undefined;
      if (nFiles > 0) {
        const cache = await caches.open(SHARE_CACHE);
        try {
          let rejected: unknown = null;
          const results = await takeAndUpload(cache, nFiles, (f) => api.upload(f, params.get("text") || undefined, vaults), (_f, e) => { rejected = e; });
          // the server says why it refused a file (e.g. 415 "That file isn't an image or a video") — show its words
          if (!results.length) return { kind: "error", msg: rejected ? errorText(rejected) ?? "That file couldn't be saved." : `The shared ${nFiles > 1 ? "files were" : "file was"} lost on the way — please share ${nFiles > 1 ? "them" : "it"} again.` };
          markOnboarded(); // sharing works on this device, so skip the setup flow
          return { kind: "saved", id: results[0].id, duplicate: results[0].duplicate, retried: wasRetried(results[0] as ShareReply), count: results.length, added: results[0].added_to ?? [] };
        } catch (e) {
          if (!unreachable(e)) throw e;
          // Mac unreachable: move the remaining files into the phone outbox.
          let queued = 0;
          for (let i = 0; i < nFiles; i++) {
            const r = await cache.match(`/share-inbox/${i}`);
            if (!r) continue;
            await outbox.queue({ file: await r.blob(), filename: decodeURIComponent(r.headers.get("x-filename") || "shared.jpg"), note: params.get("text") || undefined, vaults });
            await cache.delete(`/share-inbox/${i}`);
            queued++;
          }
          return { kind: "queued", count: queued };
        }
      }
      try {
        const r = await api.share(shared, undefined, vaults);
        if (r.followed_creator) return { kind: "following", ...r.followed_creator };
        markOnboarded();
        return { kind: "saved", id: r.id, duplicate: r.duplicate, retried: wasRetried(r as ShareReply), count: 1, added: r.added_to ?? [] };
      } catch (e) {
        if (!unreachable(e)) throw e;
        await outbox.queue({ text: shared, vaults });
        return { kind: "queued", count: 1 };
      }
    })()
      .then(setState)
      .catch((e: unknown) => { if (!(e instanceof ApiError && e.status === 401)) setState({ kind: "error", msg: errorText(e) ?? "Something went wrong." }); })
      .finally(() => clearTimeout(slowT));
  }, [attempt]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (state.kind === "saved" || state.kind === "queued" || state.kind === "following") buzz(10); }, [state.kind]);

  // While the page is open, follow the item through the pipeline (paused while hidden).
  const savedId = state.kind === "saved" ? state.id : null;
  useEffect(() => {
    if (savedId == null) return;
    let alive = true, timer = 0;
    const tick = async () => {
      if (!alive) return;
      if (document.visibilityState === "visible") {
        try {
          const r = await api.reel(savedId);
          if (!alive) return;
          setItem(r);
          if (r.status === "processing" && r.current_step) {
            setSteps((s) => (s[s.length - 1] === r.current_step ? s : [...s.filter((x) => x !== r.current_step), r.current_step!]));
          }
          // The notes land before the item is ready (it's still checked, its edit analysed, filed): buzz once, then
          // keep polling so the result refines in place.
          if (hasNotes(r) && !buzzed.current) { buzzed.current = true; buzz([8, 40, 12]); }
          if (r.status === "ready" || r.status === "failed") return;
        } catch { /* try again on the next tick */ }
      }
      if (alive) timer = window.setTimeout(tick, 2500);
    };
    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [savedId]);

  // Note saves itself shortly after typing stops.
  useEffect(() => {
    if (state.kind !== "saved" || !note.trim()) return;
    setNoteState("saving");
    const t = setTimeout(async () => {
      try { await api.patchReel(state.id, { note: note.trim() }); setNoteState("saved"); } catch { setNoteState(""); }
    }, 800);
    return () => clearTimeout(t);
  }, [note, state]);

  // Done: back to the app you shared from when this was opened inside Scrollback; a share-sheet launch has no
  // in-app history, so close the window (an installed share target) and fall back to Today if that's not allowed.
  function leave() {
    if (canGoBack()) nav(-1);
    else { window.close(); setTimeout(() => nav("/", { replace: true }), 150); }
  }

  const label = nFiles ? filesNoun(nFiles, filesKind) : shortUrl(shared);
  const preview = label ? (
    <div className="mx-auto mt-1 inline-flex max-w-full items-center gap-2 rounded-full bg-muted py-1.5 pr-3.5 pl-3 text-meta font-semibold text-muted-foreground [&_svg]:size-4 [&_svg]:flex-none">
      <Icon name={kind} /><span className="truncate">{label}</span>
    </div>
  ) : null;

  const status = item?.status ?? "queued";
  const showResult = state.kind === "saved" && hasNotes(item);

  return (
    <div className="mx-auto -mb-8 flex min-h-dvh w-full max-w-[460px] flex-col">
      <header className="flex min-h-14 items-center justify-center pt-[env(safe-area-inset-top)]">
        <Link to="/" aria-label="Scrollback — open your library" className="rounded-lg press"><Logo /></Link>
      </header>

      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={state.kind} className="flex flex-1 flex-col"
          initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.24, ease: EASE }}>

          {state.kind === "empty" && <>
            <Hero tone="muted" icon={<ClipboardPaste />} title="Nothing came through">
              The share arrived empty. Try again from the app you were in — tap <b className="font-semibold text-foreground">Share</b>, then <b className="font-semibold text-foreground">Scrollback</b> — or paste the link here.
            </Hero>
            <Actions>
              <Button variant="secondary" size="lg" onClick={() => nav("/")}>Open library</Button>
              <Button size="lg" onClick={() => setAdding(true)}>Paste a link</Button>
            </Actions>
          </>}

          {state.kind === "saving" && <>
            <Hero tone="muted" icon={<Spinner />} title={nFiles > 1 ? `Saving ${filesNoun(nFiles, filesKind)}…` : "Saving…"}>
              {preview}
              {slow && <p className="mt-4 animate-rise">{ServerName()} is slow to answer. If it's asleep, this will be kept on this phone instead.</p>}
            </Hero>
          </>}

          {state.kind === "error" && <>
            <Hero tone="danger" icon={<AlertTriangle />} title="Couldn't save that">
              {preview}
              <p className="mt-3">{state.msg}</p>
            </Hero>
            <Actions>
              <Button variant="secondary" size="lg" onClick={() => nav("/")}>Open library</Button>
              <Button size="lg" onClick={() => setAttempt((a) => a + 1)}>Try again</Button>
            </Actions>
          </>}

          {state.kind === "following" && <>
            <Hero tone="ok" icon={<UserRoundCheck />} title={`Following @${state.handle}`}>
              <p className="mt-2">
                {state.platform === "youtube" ? "New videos and Shorts will be saved automatically, and you'll get a notification."
                  : "Instagram doesn't allow automatic checks, so share their new reels as you see them. You can see what works for them on their page."}
              </p>
            </Hero>
            <Actions>
              <Button variant="secondary" size="lg" onClick={() => nav(`/creators/${state.id}`)}>Open creator</Button>
              <Button size="lg" onClick={leave}>Done</Button>
            </Actions>
          </>}

          {state.kind === "queued" && <>
            <Hero tone="muted" icon={<Smartphone />} title="Waiting on this phone">
              {preview}
              <p className="mt-3">{ServerName()} can't be reached right now, so this is kept here. It'll sync and be understood as soon as it's back — nothing is lost.</p>
            </Hero>
            {outbox.count > 0 && (
              <p className="mt-5 text-center text-meta font-semibold text-muted-foreground">
                <span className="tabular">{outbox.count}</span> {outbox.count === 1 ? "share" : "shares"} waiting · they'll go on their own
              </p>
            )}
            <Actions><Button size="lg" className="col-span-2" onClick={leave}>Done</Button></Actions>
          </>}

          {state.kind === "saved" && <>
            <Hero tone={item?.status === "failed" ? "danger" : "ok"} compact={showResult}
              icon={item?.status === "failed" ? <AlertTriangle /> : <DrawnCheck />}
              title={item?.status === "failed" ? "Saved, but stuck" : state.retried ? "Trying again" : state.duplicate ? "Already saved" : state.count > 1 ? `Saved ${filesNoun(state.count, filesKind)}` : nFiles ? "Saved" : `Saved · ${kindLabel(kind)}`}>
              {!showResult && preview}
            </Hero>

            {showResult && item ? <>
                <Result r={item} />
                {item.status !== "ready" && <Refining status={item.status} step={item.current_step ?? null} />}
              </>
              : item?.status === "failed" ? (
                <div role="status" className="mt-6 rounded-2xl bg-destructive/8 px-4 py-3.5 text-center">
                  <p className="font-semibold text-destructive">{ERROR_TITLE[item.error_code || ""] || "Couldn't finish this one"}</p>
                  <p className="mt-0.5 text-sm text-muted-foreground text-pretty">{item.error ? `${item.error} ` : ""}It's saved — open it to fix or retry.</p>
                  <Button variant="secondary" size="sm" className="mt-3" onClick={() => nav(`/reels/${state.id}`)}>Open it</Button>
                </div>
              ) : (
                <Progress status={status} step={item?.current_step ?? null} steps={steps}
                  hint={state.retried ? "It didn't work last time, so it's being tried again now."
                    : state.duplicate ? "It's already in your library and still being understood."
                    : "Usually about a minute. You can leave — it keeps going."} />
              )}

            {item?.status !== "failed" && <ComeBack />}

            {item && editableVaults(me.data?.vaults).length > 1 && (() => {
              const mine = new Set(editableVaults(me.data?.vaults).map((v) => v.id));
              const value = (item.vaults ?? []).filter((v) => mine.has(v.id)).map((v) => v.id);
              return (
                <div className="mt-8">
                  <VaultPicker label="Saved to" vaults={me.data?.vaults} value={value.length ? value : [me.data!.personal_vault_id]} disabled={vaultBusy}
                    onChange={async (next) => {
                      setVaultBusy(true);
                      try {
                        const r = await vaultsApi.setReelVaults(state.id, next);
                        rememberVaults(next);
                        setItem((cur) => (cur ? { ...cur, vaults: r.vaults } : cur));
                        qc.invalidateQueries({ queryKey: ["me"] });
                      } catch (e) { toast(`Couldn't change where it's saved. ${errorText(e) ?? ""}`.trim()); }
                      finally { setVaultBusy(false); }
                    }} />
                  {state.duplicate && state.added.length > 0 && (
                    <p className="mt-2 text-meta text-muted-foreground">
                      You had it already — now it's in {listNames(state.added.map((id) => { const v = me.data?.vaults.find((x) => x.id === id); return v ? vaultName(v) : "a vault"; }))} too.
                    </p>
                  )}
                </div>
              );
            })()}

            <div className="mt-8">
              <div className="mb-2.5 font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">Add to a collection</div>
              <CollectionPicker reelId={state.id} value={item?.collections ?? []} />
            </div>

            <div className="mt-6">
              <Textarea rows={2} placeholder={(item?.vaults ?? []).some((v) => v.kind === "shared") ? "Why I saved this (optional — only you see it)" : "Why I saved this (optional)"} value={note} onChange={(e) => setNote(e.target.value)} aria-label="Why I saved this"
                className="min-h-[72px] font-serif text-[16px] leading-6" />
              <div className="relative z-10 mt-1.5 h-4 text-meta font-medium text-muted-foreground" aria-live="polite">
                {noteState === "saving" ? "Saving note…" : noteState === "saved" ? <span className="inline-flex items-center gap-1 text-success"><Check className="size-3.5" />Note saved</span> : "Saves as you type"}
              </div>
            </div>

            <Actions>
              <Button variant="secondary" size="lg" onClick={() => nav(`/reels/${state.id}`)}>View</Button>
              <Button size="lg" onClick={leave}>Done</Button>
            </Actions>
          </>}
        </motion.div>
      </AnimatePresence>
      {adding && <AddSheet onClose={() => setAdding(false)} />}
    </div>
  );
}

const TONE = {
  ok: "bg-success/14 text-success",
  muted: "bg-muted text-muted-foreground",
  danger: "bg-destructive/10 text-destructive",
} as const;

function Hero({ tone, icon, title, compact, children }: { tone: keyof typeof TONE; icon: React.ReactNode; title: string; compact?: boolean; children?: React.ReactNode }) {
  return (
    <div className={cn("flex flex-col items-center text-center transition-[padding] duration-500 ease-out-quint", compact ? "pt-4" : "pt-[12dvh]")}>
      <div className={cn("grid place-items-center rounded-[22px] transition-all duration-500 ease-out-quint [&_svg]:size-8", TONE[tone],
        compact ? "mb-3 size-12 rounded-2xl [&_svg]:size-6" : "mb-5 size-[72px]")}>{icon}</div>
      <h1 className="font-display text-title font-semibold text-balance">{title}</h1>
      <div className="mt-2 max-w-[36ch] text-[15px] text-muted-foreground text-pretty">{children}</div>
    </div>
  );
}

function Actions({ children }: { children: React.ReactNode }) {
  return (
    <BottomBar className="mt-auto grid grid-cols-[1fr_1.4fr] gap-2.5 bg-gradient-to-b from-transparent to-background to-30% pt-10 pb-[max(16px,env(safe-area-inset-bottom))]">
      {children}
    </BottomBar>
  );
}

function DrawnCheck() {
  const reduce = useReducedMotion();
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <motion.path d="M5 12.5l4.5 4.5L19 7.5" initial={reduce ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.36, delay: 0.08, ease: EASE }} />
    </svg>
  );
}

function Spinner() {
  return <span role="status" aria-label="Saving" className="size-7 animate-spin rounded-full border-[2.5px] border-current/20 border-t-current" />;
}

function Progress({ status, step, steps, hint }: { status: string; step: string | null; steps: string[]; hint: string }) {
  const p = pipelineProgress(status, step);
  const done = steps.filter((s) => s !== step);
  return (
    <div className="mt-8" role="status" aria-live="polite">
      <div className="relative h-1 overflow-hidden rounded-full bg-border">
        <i className="absolute inset-0 origin-left rounded-full bg-primary transition-transform duration-700 ease-out-quint" style={{ transform: `scaleX(${p.frac})` }} />
      </div>
      <ol className="mt-4 space-y-1.5">
        {done.map((s) => (
          <motion.li key={s} layout="position" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} transition={{ duration: 0.24, ease: EASE }}
            className="flex items-center gap-2.5 text-sm font-medium text-muted-foreground">
            <span className="grid size-5 place-items-center rounded-full bg-success/14 text-success"><Check className="size-3" strokeWidth={3} /></span>
            {STEP_DONE[s] ?? s}
          </motion.li>
        ))}
        <li className="flex items-center gap-2.5 text-sm font-semibold text-foreground">
          <span className="grid size-5 place-items-center"><i className="size-2 animate-blink rounded-full bg-primary" /></span>
          <AnimatePresence mode="wait" initial={false}>
            <motion.span key={p.label} initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -5 }} transition={{ duration: 0.2, ease: EASE }}>
              {p.label}…
            </motion.span>
          </AnimatePresence>
        </li>
      </ol>
      <p className="mt-3 text-meta font-medium text-subtle-foreground">{hint}</p>
    </div>
  );
}

/** Under an early result: the notes are in, the rest (checking, the edit, filing) is still going. Quiet on purpose. */
function Refining({ status, step }: { status: string; step: string | null }) {
  const p = pipelineProgress(status, step);
  return (
    <p role="status" aria-live="polite" className="mt-3 flex items-center justify-center gap-2 text-meta font-medium text-subtle-foreground">
      <i aria-hidden className="size-1.5 animate-blink rounded-full bg-primary" />
      <span>{p.label}… the notes may sharpen in a moment.</span>
    </p>
  );
}

/* Most saves are never opened again, and the share screen is the one screen every save passes through. So it carries
 * the single most useful way back: turn on the daily question (once, until dismissed), else today's Recall. */
const PUSH_ASK_KEY = "sb:push-ask-dismissed";
const PUSH_ASK_SNOOZE_MS = 30 * 24 * 3600 * 1000;

function pushAskSnoozed(): boolean {
  try { return Date.now() - Number(localStorage.getItem(PUSH_ASK_KEY) || 0) < PUSH_ASK_SNOOZE_MS; } catch { return true; }
}

function ComeBack() {
  const [ask, setAsk] = useState(false);
  const [due, setDue] = useState(0);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    if (pushSupported() && !pushAskSnoozed()) currentSubscription().then((x) => live && setAsk(!x)).catch(() => {});
    req<{ cards: unknown[] }>("/api/review/today", {}, { authRedirect: false })
      .then((r) => live && setDue(r.cards.length)).catch(() => {});
    return () => { live = false; };
  }, []);
  const snooze = () => { try { localStorage.setItem(PUSH_ASK_KEY, String(Date.now())); } catch { /* private mode */ } setAsk(false); };

  if (ask) {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.36, ease: EASE }}
        className="mt-6 rounded-2xl bg-muted px-4 py-3.5">
        <div className="flex gap-3">
          <BellRing className="mt-0.5 size-5 flex-none text-primary" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="font-semibold">Want this back when it counts?</p>
            <p className="mt-0.5 text-sm text-muted-foreground text-pretty">Once a day, Scrollback asks you one question from what you've saved. It takes a minute and it's how saves turn into things you remember.</p>
          </div>
        </div>
        <div className="mt-3 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={snooze}>Not now</Button>
          <Button size="sm" disabled={busy} onClick={async () => {
            setBusy(true);
            try { await enablePush(); toast("You'll get one question a day"); setAsk(false); }
            catch (e) { toast(errorText(e) ?? "Couldn't turn on notifications"); snooze(); }
            finally { setBusy(false); }
          }}>Turn on</Button>
        </div>
      </motion.div>
    );
  }
  if (!due) return null;
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.36, ease: EASE }}>
      <Link to="/recall" className="mt-6 flex min-h-14 items-center gap-3 rounded-2xl bg-muted px-4 py-3 press">
        <Brain className="size-5 flex-none text-primary" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">{due === 1 ? "1 question waiting" : `${due} questions waiting`}</span>
          <span className="block text-sm text-muted-foreground">From things you saved before · about a minute</span>
        </span>
        <ChevronRight className="size-5 flex-none text-muted-foreground" aria-hidden />
      </Link>
    </motion.div>
  );
}

function Result({ r }: { r: ReelDetail }) {
  const title = r.title || r.source_title || "Saved";
  const points = topInsights(r.insights, 3);
  const lang = (t: string | null) => (isHindi(t) ? "hi" : undefined);
  return (
    <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.42, ease: EASE }}
      className="mt-5 rounded-2xl border border-border bg-card p-5 shadow-card dark:border-transparent">
      {r.topics[0] && <div className="mb-1.5 text-meta"><TopicTag t={r.topics[0]} link={false} /></div>}
      <h2 className="font-display text-heading font-semibold text-pretty [&:lang(hi)]:font-sans [&:lang(hi)]:leading-8" lang={lang(title)}>{title}</h2>
      {r.partial && <p className="mt-1.5 text-meta font-medium text-muted-foreground">Video wasn't available — understood from the caption and cover.</p>}
      {points.length > 0 ? (
        <ol className="mt-3">
          {points.map((p, i) => (
            <motion.li key={p.id} lang={lang(p.text)} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.36, ease: EASE, delay: 0.12 + i * 0.06 }}
              className="flex gap-3 border-t border-border py-2.5 font-serif text-[16px] leading-6 [&:lang(hi)]:leading-7">
              <span className="tabular w-3 flex-none pt-px font-sans text-meta font-bold text-subtle-foreground">{i + 1}</span>{p.text}
            </motion.li>
          ))}
        </ol>
      ) : r.summary && <p className="mt-2.5 font-serif text-[16px] leading-6 text-muted-foreground" lang={lang(r.summary)}>{r.summary}</p>}
    </motion.div>
  );
}
