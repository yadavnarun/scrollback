import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  Bell, Blocks, BookOpenCheck, ChevronDown, ChevronRight, Cpu, DatabaseBackup, Download, FlaskConical, Globe, HardDrive, LogOut, PencilLine,
  RefreshCw, RotateCcw, Smartphone, Sparkles, Trash2, Upload, UserRound, UsersRound, Vault as VaultIcon, Wand2, Workflow, FolderInput,
} from "lucide-react";
import { Avatar, useMe, useScopeLabel } from "../components/vaults";
import { hasShared } from "../lib/vaults";
import { confirmDialog, ErrorState, errorText, Health, Icon, SectionLabel, toast, TopBar, useApi, useHealth } from "../components/kit";
import { Markdown } from "../components/Markdown";
import { Button } from "../components/ui/button";
import { Skeleton } from "../components/ui/skeleton";
import { Switch } from "../components/ui/switch";
import { Textarea } from "../components/ui/textarea";
import { api, req, type AiStatus, type AiTest, type AppSettings } from "../lib/api";
import { envFile, envFileWhere, restartCommand, serverName } from "../lib/deployment";
import { COOKIES_HELP } from "../lib/ux";
import { currentSubscription, disablePush, enablePush, pushSupported } from "../lib/push";
import { timeAgo } from "../lib/util";
import { cn } from "../lib/utils";
import { useOutbox } from "../state/outbox";
import { useAddSample } from "../components/sample";
import { Badge, Code, INLINE_LINK, ROW, Row, Rows } from "./settings/rows";

/** The sample library (backend/app/sample.py): remove it once you've had a look, or add it to explore. */
function SampleRow() {
  const qc = useQueryClient();
  const status = useApi(["sample"], () => api.sampleStatus());
  const add = useAddSample();
  const [busy, setBusy] = useState(false);
  const n = status.data?.count ?? 0;
  if (!status.data) return null;
  const remove = async () => {
    if (!await confirmDialog({
      title: "Remove the sample library?",
      body: `The ${n} made-up items, their Recall cards and the sample chats and collections go. Your own saves stay as they are.`,
      confirm: "Remove sample library", danger: true,
    })) return;
    setBusy(true);
    try { const r = await api.removeSample(); toast(`Removed ${r.removed} sample item${r.removed === 1 ? "" : "s"}`); await qc.invalidateQueries(); }
    catch (e) { toast(errorText(e) ?? "Couldn't remove the sample library"); }
    finally { setBusy(false); }
  };
  return n > 0
    ? <Row id="sample" icon={<FlaskConical />} title="Sample library" badge={<Badge tone="warn">In your library</Badge>}
        actions={<Button size="sm" variant="destructive" disabled={busy} onClick={remove}><Trash2 />{busy ? "Removing…" : "Remove sample library"}</Button>}>
        <span className="tabular">{n}</span> made-up items, each marked Sample, sit alongside your own saves.
      </Row>
    : <Row id="sample" icon={<FlaskConical />} title="Sample library"
        actions={<Button size="sm" variant="secondary" disabled={add.busy} onClick={add.add}>{add.busy ? "Adding…" : "Add sample library"}</Button>}>
        A small made-up library to explore Today, Recall and Ask. Remove it here any time.
      </Row>;
}

type LearnedProfile = { markdown: string; learned_markdown: string; edited: boolean; built_at: string | null;
  signals_count: number; signals_total: number; items_count: number; rebuilding: boolean };
const profileApi = {
  get: () => req<LearnedProfile>("/api/profile"),
  save: (markdown: string | null) => req<LearnedProfile>("/api/profile", { method: "PUT", body: JSON.stringify({ markdown }) }),
  rebuild: () => req<{ queued: boolean }>("/api/profile/rebuild", { method: "POST" }),
};
const msg = (e: unknown) => errorText(e) ?? "Something went wrong";

/* ------------------------------------------------------------------------------------------------
 * Rows
 * ---------------------------------------------------------------------------------------------- */

/* ------------------------------------------------------------------------------------------------
 * AI provider
 * ---------------------------------------------------------------------------------------------- */

/** "sonnet / haiku": the distinct models in task order. */
function modelLine(models: Record<string, string | null | undefined>): string {
  return [...new Set(["pipeline", "ask", "fast"].map((t) => models[t]).filter((m): m is string => !!m && m !== "default"))].join(" / ");
}

function AiRow({ s, owner }: { s: AppSettings; owner: boolean }) {
  const ai: AiStatus | undefined = s.ai;
  const [test, setTest] = useState<AiTest | null>(null);
  const [testing, setTesting] = useState(false);
  const qc = useQueryClient();
  async function runTest() {
    setTesting(true); setTest(null);
    try { setTest(await api.testAi()); } catch (e) { setTest({ ok: false, message: msg(e) }); }
    finally { setTesting(false); qc.invalidateQueries({ queryKey: ["settings"] }); }
  }
  const actions = owner ? <>
    <Button size="sm" variant="secondary" disabled={testing} onClick={runTest}><Sparkles />{testing ? "Testing…" : "Test AI"}</Button>
  </> : undefined;
  const result = test && (
    <span role="status" className={cn("mt-1 block", test.ok ? "text-success" : "text-destructive")}>{test.message}</span>
  );
  if (!ai) {
    return (
      <Row id="ai" icon={<Sparkles />} title="AI" badge={<Badge tone={s.claude_cli_available ? "ok" : "bad"}>{s.claude_cli_available ? "Ready" : "Not found"}</Badge>} actions={actions}>
        {s.claude_cli_available ? `Claude Code on ${serverName(s.deployment)} · ${modelLine(s.models)}` : `Install Claude Code and sign in on ${serverName(s.deployment)}.`}
        {result}
      </Row>
    );
  }
  const models = modelLine(ai.models);
  const d = s.deployment;
  return (
    <Row id="ai" icon={<Sparkles />} title="AI" badge={<Badge tone={ai.ok ? "ok" : "bad"}>{ai.ok ? "Ready" : "Needs attention"}</Badge>} actions={actions}>
      <span className="font-medium text-foreground/80">{ai.label || ai.provider}</span>{models && <> · {models}</>}
      {!ai.ok && ai.detail && <span className="mt-1 block text-destructive">{ai.detail}</span>}
      {!ai.ok && !!ai.health?.missing_keys?.length && (
        <span className="mt-1 block">
          Missing in <Code>{envFile(d)}</Code> {envFileWhere(d)}: {ai.health.missing_keys.map((k, i) => <span key={k}>{i > 0 && ", "}<Code>{k}</Code></span>)}.
          {" "}Add {ai.health.missing_keys.length > 1 ? "them" : "it"}, then run <Code>{restartCommand(d)}</Code>.
        </span>
      )}
      {result}
    </Row>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Learned profile
 * ---------------------------------------------------------------------------------------------- */

/** Self-learning: what the app has inferred about the owner from what they save, star, read, search and skip.
 *  It shapes "Try it" suggestions and Ask answers; the owner can correct it, and their words win. */
function LearnedProfileCard() {
  const p = useApi(["profile"], () => profileApi.get(), { refetchInterval: (q) => (q.state.data?.rebuilding ? 8000 : false) });
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    try { await fn(); toast(ok); await p.refetch(); } catch (e) { toast(msg(e)); } finally { setBusy(false); }
  }

  const shell = "rounded-2xl border border-border bg-card p-5 shadow-card dark:border-transparent";
  if (!p.data) {
    return p.error
      ? <div className={cn(shell, "text-sm text-muted-foreground")}>{msg(p.error)} <Button variant="link" size="xs" onClick={() => p.refetch()}>Try again</Button></div>
      : <div className={shell} aria-busy="true"><Skeleton className="h-4 w-1/3" /><Skeleton className="mt-3 h-3.5 w-[92%]" /><Skeleton className="mt-2 h-3.5 w-4/5" /><Skeleton className="mt-2 h-3.5 w-3/5" /></div>;
  }
  const d = p.data;
  return (
    <div className={shell}>
      {d.edited && draft === null && (
        <p className="mb-3 inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1 text-meta font-semibold text-foreground/80"><PencilLine className="size-3.5" />Using your edited version</p>
      )}
      {draft !== null ? (
        <Textarea className="min-h-[260px] font-mono text-[14px] leading-[22px]" value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="Your profile"
          placeholder="What you're into, what you're building, and the kind of takeaways you want" autoFocus />
      ) : d.markdown ? (
        <Markdown text={d.markdown} citations={[]} onCite={() => {}}
          className="text-[15.5px] leading-[25px] [&_h4]:mt-5 [&_h4]:mb-1 [&_h4]:text-base [&_h4:first-child]:mt-0 [&_li]:my-1" />
      ) : (
        <p className="font-serif text-reading text-muted-foreground">{d.rebuilding ? "Learning from your library…" : "Nothing learned yet — it builds itself as you save, star and read."}</p>
      )}
      <div className="mt-4 flex flex-wrap gap-x-3 gap-y-1 text-meta font-medium text-subtle-foreground">
        {d.built_at && <span>Learned {timeAgo(d.built_at)}</span>}
        <span className="tabular">{d.signals_total} signal{d.signals_total === 1 ? "" : "s"} so far</span>
        {d.rebuilding && <span className="inline-flex items-center gap-1.5 text-muted-foreground"><i className="size-1.5 animate-blink rounded-full bg-primary" />Updating…</span>}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {draft !== null ? <>
          <Button size="sm" disabled={busy} onClick={() => run(async () => { await profileApi.save(draft.trim() || null); setDraft(null); }, "Profile saved — it'll shape suggestions from now on")}>Save</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setDraft(null)}>Cancel</Button>
        </> : <>
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => setDraft(d.markdown)}><PencilLine />Edit</Button>
          {d.edited && <Button size="sm" variant="secondary" disabled={busy} onClick={() => run(() => profileApi.save(null), "Back to the learned profile")}><RotateCcw />Reset to learned</Button>}
          <Button size="sm" variant="ghost" disabled={busy || d.rebuilding} onClick={() => run(() => profileApi.rebuild(), "Re-learning — takes a minute")}><RefreshCw />Rebuild now</Button>
        </>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Page
 * ---------------------------------------------------------------------------------------------- */

export default function Settings() {
  const qc = useQueryClient();
  const s = useApi(["settings"], () => api.settings());
  const stats = useApi(["stats"], () => api.stats());
  const topics = useApi(["topics"], () => api.topics());
  const outbox = useOutbox();
  const health = useHealth(outbox.count);
  const file = useRef<HTMLInputElement>(null);
  const [advanced, setAdvanced] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const nav = useNavigate();
  const [push, setPush] = useState<boolean | null>(null);
  const [pushBusy, setPushBusy] = useState(false);
  useEffect(() => { currentSubscription().then((x) => setPush(!!x)).catch(() => setPush(false)); }, []);

  // deep links (#instagram, #reddit) from error fixes
  useEffect(() => {
    if (!s.data || !location.hash) return;
    document.getElementById(location.hash.slice(1))?.scrollIntoView({ block: "center" });
  }, [s.data]);

  async function upload(f: File) {
    try { await api.uploadCookies(f); toast("Instagram cookies updated"); qc.invalidateQueries({ queryKey: ["settings"] }); } catch (e) { toast(msg(e)); }
  }
  async function togglePush(on: boolean) {
    setPushBusy(true);
    try {
      if (on) { await enablePush(); setPush(true); toast("Notifications on"); }
      else { await disablePush(); setPush(false); toast("Notifications off"); }
    } catch (e) { toast(msg(e)); } finally { setPushBusy(false); }
  }
  async function testPush() {
    try {
      const r = await (await fetch("/api/push/test", { method: "POST", credentials: "include" })).json();
      if (r.delivered) toast("Sent a test");
      else if (r.error) toast(r.error);
      else { setPush(false); toast("This phone isn't registered any more — turn notifications on again"); }
    } catch { toast(`Couldn't reach ${serverName()}`); }
  }
  async function syncNow() {
    setSyncing(true);
    try { const n = await outbox.flush(); toast(n ? `Sent ${n} to ${serverName()}` : `Still can't reach ${serverName()} — they'll keep waiting`); }
    finally { setSyncing(false); }
  }

  const d = s.data;
  const st = stats.data;
  const me = useMe();
  const owner = me.data ? me.data.user.role === "owner" : true; // until we know, as before (single-owner installs)
  const shared = (me.data?.vaults ?? []).filter((v) => v.kind === "shared");
  const { scope, label: scopeLabel } = useScopeLabel();
  const aiName = d?.ai?.label || "your AI provider";

  return (
    <>
      <TopBar back title="Settings" />
      {health && health.kind !== "ok" && <div className="mt-1"><Health h={health} /></div>}

      {!d ? (
        s.error ? (
          <ErrorState error={s.error} onRetry={() => s.refetch()} />
        ) : (
          <div aria-busy="true" aria-label="Loading" className="mt-9 space-y-6">
            {[0, 1, 2, 3].map((n) => (
              <div key={n} className="flex gap-3.5" style={{ opacity: 1 - n * 0.18 }}>
                <Skeleton className="size-9 rounded-[10px]" /><div className="flex-1"><Skeleton className="h-4 w-2/5" /><Skeleton className="mt-2 h-3.5 w-4/5" /></div>
              </div>
            ))}
          </div>
        )
      ) : <>
        <SectionLabel className="mt-6">You and your people</SectionLabel>
        <Rows>
          <Row icon={me.data ? <Avatar name={me.data.user.name} id={me.data.user.id} size="sm" className="size-9 rounded-[10px] text-[12px]" /> : <UserRound />}
            title={me.data ? me.data.user.name : "Account"} to="/settings/account">
            Your name, signed-in devices and access tokens for the browser extension and iOS Shortcut.
          </Row>
          <Row icon={<VaultIcon />} title="Vaults" to="/settings/vaults"
            badge={shared.length ? <span className="tabular text-meta font-semibold text-subtle-foreground">{shared.length} shared</span> : undefined}>
            {shared.length ? "Libraries you share — their people, roles and what each one is for." : "Share a library with your team, family or study group."}
          </Row>
          <Row icon={<FolderInput />} title="Import many" to="/import">
            Bring in Instagram saved posts, YouTube playlists, browser bookmarks, Pocket, Raindrop or Readwise.
          </Row>
          {owner && me.data && (
            <Row icon={<UsersRound />} title="Members" to="/settings/members">
              Everyone on this Scrollback, invite links, and signing someone out.
            </Row>
          )}
        </Rows>

        <SectionLabel>Status</SectionLabel>
        <Rows>
          <Row icon={<Cpu />} title={`Processing on ${serverName(d.deployment)}`}
            badge={st ? <Badge tone={st.worker_alive ? "ok" : "bad"}>{st.worker_alive ? "Running" : "Stopped"}</Badge> : <Badge tone="idle">Checking</Badge>}>
            {st == null ? "Checking…" : st.worker_alive
              ? (st.processing ? <><span className="tabular">{st.processing}</span> in progress</> : "Idle — ready for your next share")
              : d.deployment === "docker"
                ? <>It restarts by itself; if it doesn't, run <Code>docker compose up -d</Code> on your server and check <Code>docker compose logs worker</Code>.</>
                : <>It restarts by itself; if it doesn't, run <Code>deploy/scrollback restart</Code> on your Mac.</>}
          </Row>
          <AiRow s={d} owner={owner} />
          {owner && <Row icon={<Workflow />} title="Pipeline & AI" to="/settings/pipeline">
            Steps each save goes through, the AI provider and models, Recall and digest — saved to <Code>scrollback.yaml</Code>.
          </Row>}
          <Row icon={<DatabaseBackup />} title="Backups" badge={<Badge tone={d.last_backup ? "ok" : "idle"}>{d.last_backup ? "On" : "Pending"}</Badge>}>
            {d.last_backup
              ? d.deployment === "docker"
                ? <>Last backup {d.last_backup}. Kept 14 days in <Code>backups/</Code> in the <Code>data</Code> volume on your server.</>
                : <>Last backup {d.last_backup}. Kept 14 days in <Code>data/backups</Code> on your Mac.</>
              : "No backup yet — one is made every day."}
          </Row>
          <Row icon={<Smartphone />} title="Waiting on this phone"
            badge={<Badge tone={outbox.count ? "warn" : "ok"}>{outbox.count ? <span className="tabular">{outbox.count} waiting</span> : "All synced"}</Badge>}
            actions={outbox.count ? <Button size="sm" variant="secondary" disabled={syncing} onClick={syncNow}><RefreshCw className={cn(syncing && "animate-spin")} />Sync now</Button> : undefined}>
            {outbox.count ? `Shares made while ${serverName(d.deployment)} was out of reach. They send themselves when it's back.` : "Shares made offline wait here, then sync on their own."}
          </Row>
        </Rows>

        <SectionLabel>This device</SectionLabel>
        <Rows>
          <Row icon={<Wand2 />} title="Set up this device" to="/welcome?from=settings">
            Install the app, add Scrollback to your share sheet (or the iOS Shortcut), and connect the browser extension.
          </Row>
          <Row icon={<Blocks />} title="Browser extension" to="/welcome?step=1&platform=desktop&from=settings">
            Save any page from Chrome, Edge or Firefox on your computer in one click.
          </Row>
          <div className={ROW}>
            <span className="grid size-9 flex-none place-items-center rounded-[10px] bg-muted text-muted-foreground [&_svg]:size-[18px]"><Bell /></span>
            <div className="min-w-0 flex-1">
              <div className="flex min-h-9 items-center gap-3">
                <label htmlFor="push" className="min-w-0 flex-1 text-[15.5px] font-semibold">Notifications</label>
                {pushSupported() && (
                  <span className="relative -my-1 grid h-11 place-items-center">
                    <Switch id="push" checked={!!push} disabled={push === null || pushBusy} onCheckedChange={togglePush} />
                  </span>
                )}
              </div>
              <div className="-mt-1 text-sm leading-5 text-muted-foreground">
                {!pushSupported() ? "This browser can't show notifications." :
                  push ? "When a save is filed or fails, plus one Recall reminder a day." : "Hear when saves are filed or fail, plus a daily Recall reminder."}
              </div>
              {push && <div className="mt-2.5"><Button size="sm" variant="secondary" onClick={testPush}>Send a test</Button></div>}
            </div>
          </div>
        </Rows>

        <SectionLabel>Sources</SectionLabel>
        <Rows>
          <Row id="instagram" icon={<Icon name="instagram" />} title="Instagram"
            badge={<Badge tone={d.cookies_uploaded ? "ok" : "warn"}>{d.cookies_uploaded ? "Signed in" : "Needs cookies"}</Badge>}
            actions={owner ? <>
              <input ref={file} type="file" accept=".txt,text/plain" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
              <Button size="sm" variant="secondary" onClick={() => file.current?.click()}><Upload />{d.cookies_uploaded ? "Replace cookies.txt" : "Upload cookies.txt"}</Button>
            </> : undefined}>
            {d.cookies_uploaded ? `Cookies from ${timeAgo(d.cookies_updated_at)}. Replace them when Instagram downloads start failing.`
              : "Most reels need a login. Export cookies.txt from a spare Instagram account in a desktop browser and upload it here."}
            {" "}<a className={cn(INLINE_LINK, "text-foreground decoration-border")} href={COOKIES_HELP} target="_blank" rel="noreferrer">How?</a>
          </Row>
          <Row id="reddit" icon={<Icon name="reddit" />} title="Reddit"
            badge={<Badge tone={d.reddit_configured ? "ok" : "warn"}>{d.reddit_configured ? "Key set" : "Needs a key"}</Badge>}>
            {d.reddit_configured ? "App key set — posts and threads save in full." : <>
              Create a free “script” app at <a className={cn(INLINE_LINK, "text-foreground decoration-border")} href="https://www.reddit.com/prefs/apps" target="_blank" rel="noreferrer">reddit.com/prefs/apps</a>,
              then set <Code>REDDIT_CLIENT_ID</Code> and <Code>REDDIT_CLIENT_SECRET</Code> in <Code>{envFile(d.deployment)}</Code> {envFileWhere(d.deployment)} and
              run <Code>{restartCommand(d.deployment)}</Code>.
            </>}
          </Row>
          <Row icon={<Globe />} title="Everything else" badge={<Badge tone="ok">Ready</Badge>}>
            YouTube, TikTok, X, Bluesky, Hacker News, web pages, documents, audio, screenshots and screen recordings work without setup.
          </Row>
        </Rows>

        <SectionLabel>Your library</SectionLabel>
        <Rows>
          <Row icon={<HardDrive />} title="Export everything"
            actions={<Button size="sm" variant="secondary" asChild><a href={scope === "all" ? "/api/export.zip" : `/api/export.zip?scope=${scope}`} download><Download />Download .zip</a></Button>}>
            <span className="tabular">{st?.ready ?? "–"}</span> {st?.ready === 1 ? "save" : "saves"} ready · <span className="tabular">{topics.data?.length ?? "–"}</span> topics
            {st?.processing ? <> · <span className="tabular">{st.processing}</span> still processing</> : null}
            {st?.failed ? <> · <Link to="/list?status=failed" className={cn(INLINE_LINK, "text-destructive no-underline")}>{st.failed} need{st.failed === 1 ? "s" : ""} attention</Link></> : null}.
            {" "}Markdown files that open straight in Obsidian.{hasShared(me.data?.vaults) && <> Exports {scope === "all" ? "everything you can see" : scopeLabel}, with your own notes.</>}
          </Row>
          <Row icon={<BookOpenCheck />} title="Recall cards for Anki"
            actions={<Button size="sm" variant="secondary" asChild><a href="/api/review/anki.txt" download><Download />Download</a></Button>}>
            Already review in Anki? In Anki choose <b className="font-semibold text-foreground">File › Import</b> and pick this file: one card per Recall question, with a link back to the save. Importing a newer download updates those cards instead of adding copies.
          </Row>
          <SampleRow />
        </Rows>

        <SectionLabel>What Scrollback has learned about you</SectionLabel>
        <p className="-mt-1 mb-3 text-sm text-muted-foreground">Built from what you save, star, read and skip. It shapes suggestions and answers — edit it and your words win.</p>
        <LearnedProfileCard />

        <button type="button" onClick={() => setAdvanced((a) => !a)} aria-expanded={advanced}
          className="mt-9 -mx-2 flex min-h-11 items-center gap-1.5 rounded-xl px-2 font-display text-base font-semibold tracking-[-0.012em] press hover:bg-muted/50">
          Advanced<ChevronDown className={cn("size-4 text-muted-foreground transition-transform duration-200 ease-out-quint", advanced && "rotate-180")} />
        </button>
        {advanced && (
          <div className="animate-rise">
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 text-sm">
              {[
                ["Provider", d.ai ? `${d.ai.label || d.ai.provider} (${d.ai.provider})` : "Claude Code CLI"],
                ["Understanding", d.ai?.models.pipeline || d.models.pipeline],
                ["Answers", d.ai?.models.ask || d.models.ask],
                ["Query planning", d.ai?.models.fast || d.models.fast],
                ["Speech", d.models.whisper?.split("/").pop()],
                ["On-screen text", "EasyOCR"],
                ["Shots", "TransNetV2"],
              ].map(([k, v]) => <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="min-w-0 font-medium break-words">{v || "default"}</dd></div>)}
              {d.ai?.capabilities && <><dt className="text-muted-foreground">Capabilities</dt><dd className="font-medium">
                {d.ai.capabilities.schema === "native" ? "native JSON" : "JSON by prompt"} · images {d.ai.capabilities.images} · {d.ai.capabilities.streaming === "tokens" ? "streams answers" : "answers at once"}
              </dd></>}
            </dl>
            {!!d.ai?.available?.length && (
              <p className="mt-3 text-sm text-muted-foreground">
                Switch providers with <Code>AI_PROVIDER</Code> in <Code>{envFile(d.deployment)}</Code>: {d.ai.available.map((p, i) => <span key={p}>{i > 0 && ", "}<Code>{p}</Code></span>)}.
              </p>
            )}
            <div className="mt-5 flex flex-col items-stretch gap-2 sm:items-start [&_button]:h-auto [&_button]:min-h-11 [&_button]:justify-start [&_button]:py-2.5 [&_button]:text-left [&_button]:whitespace-normal">
              {owner && <><Button variant="secondary" onClick={async () => {
                const n = st?.ready;
                if (!await confirmDialog({
                  title: `Re-run understanding on ${n != null ? `all ${n} saves` : "every save"}?`,
                  body: `Key points, topics and summaries are written again by ${aiName}. Your notes, stars and Recall progress stay. A large library can take hours; anything you share meanwhile goes first.`,
                  confirm: "Re-run understanding",
                })) return;
                try { const r = await api.reprocessAll(); toast(`Queued ${r.queued} save${r.queued === 1 ? "" : "s"}`); } catch (e) { toast(msg(e)); }
              }}><RefreshCw />Re-run understanding</Button>
              <Button variant="secondary" onClick={async () => {
                const n = st?.ready;
                if (!await confirmDialog({
                  title: `Re-process ${n != null ? `all ${n} saves` : "every save"} from scratch?`,
                  body: `Audio and frames are read again with the newest speech recognition and on-screen text, then ${aiName} understands each one again. Allow about a minute per save; anything you share meanwhile goes first.`,
                  confirm: "Re-run everything",
                })) return;
                try { const r = await api.reprocessAll("media"); toast(`Queued ${r.queued} save${r.queued === 1 ? "" : "s"}`); } catch (e) { toast(msg(e)); }
              }}><RotateCcw /><span className="flex min-w-0 flex-col">Re-run everything<span className="text-sm font-normal text-muted-foreground">Audio, frames and understanding</span></span></Button></>}
              <Button variant="ghost" className="-ml-2 self-start text-destructive hover:text-destructive" onClick={async () => {
                try { await api.logout(); nav("/login"); } catch (e) { toast(`Couldn't sign out. ${msg(e)}`); }
              }}><LogOut />Sign out on this device</Button>
            </div>
          </div>
        )}
      </>}
    </>
  );
}
