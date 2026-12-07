import { useEffect, useState, type FormEvent } from "react";
import { browser } from "wxt/browser";
import { createClient, ScrollbackError } from "@/utils/api";
import type { QueueItem } from "@/utils/queue";
import { flushQueue, queueItem } from "@/utils/queue-browser";
import { settingsItem } from "@/utils/settings";
import { normalizeToken, tokenKind } from "@/utils/token";
import { normalizeServer, originPattern } from "@/utils/url";
import { AlertIcon, Button, CheckIcon, Mark, Spinner } from "@/components/ui";

type Status = { state: "idle" } | { state: "checking" } | { state: "ok"; message: string } | { state: "error"; message: string };

const FIELD = `h-11 w-full rounded-xl border border-input bg-card px-3.5 text-[15px] placeholder:text-subtle-foreground
  focus:border-ring focus:outline-none focus:ring-3 focus:ring-ring/25`;

export function Options() {
  const [server, setServer] = useState("");
  const [token, setToken] = useState("");
  const [showToken, setShowToken] = useState(false);
  const [saved, setSaved] = useState({ server: "", token: "" });
  const [status, setStatus] = useState<Status>({ state: "idle" });
  const [shortcut, setShortcut] = useState<string>();
  const [waiting, setWaiting] = useState<QueueItem[]>([]);

  useEffect(() => {
    queueItem.getValue().then(setWaiting);
    return queueItem.watch((items) => setWaiting(items ?? []));
  }, []);

  useEffect(() => {
    settingsItem.getValue().then((s) => { setSaved(s); setServer(s.server); setToken(s.token); });
    browser.commands.getAll().then((cs) => setShortcut(cs.find((c) => c.name === "save-page")?.shortcut || undefined));
  }, []);

  /**
   * Firefox only shows a permission prompt from a user gesture, and the gesture is lost after the first `await` — so
   * permissions.request() must be the first async call in the click handler. It resolves true at once if already granted.
   */
  function connect(e: FormEvent | null, persist: boolean) {
    e?.preventDefault();
    let origin: string;
    try {
      origin = normalizeServer(server);
    } catch (err) {
      return setStatus({ state: "error", message: (err as Error).message });
    }
    const code = normalizeToken(token);
    if (!code) return setStatus({ state: "error", message: "Paste your access token." });
    setToken(code);
    const granted = browser.permissions.request({ origins: [originPattern(origin)] });
    setServer(origin);
    setStatus({ state: "checking" });
    void (async () => {
      if (!(await granted)) {
        return setStatus({ state: "error", message: `The extension needs permission to reach ${new URL(origin).host}. Try again and choose “Allow”.` });
      }
      if (persist) {
        await settingsItem.setValue({ server: origin, token: code });
        if (saved.server && originPattern(saved.server) !== originPattern(origin)) {
          browser.permissions.remove({ origins: [originPattern(saved.server)] }).catch(() => {});
        }
        setSaved({ server: origin, token: code });
      }
      try {
        const me = await createClient({ server: origin, token: code }).me();
        const who = me.user?.name ? ` as ${me.user.name}` : "";
        let sent = "";
        if (persist && (await queueItem.getValue()).length) {
          // Saves that waited for this (not connected / token refused) go now.
          const r = await flushQueue().catch(() => null);
          if (r?.sent) sent = ` Uploaded ${r.sent} waiting save${r.sent === 1 ? "" : "s"}.`;
        }
        setStatus({ state: "ok", message: persist ? `Connected${who} — you're ready to save.${sent}` : `Connection works${who}.` });
      } catch (err) {
        const msg = err instanceof ScrollbackError ? err.message : "Something went wrong.";
        setStatus({ state: "error", message: persist ? `Saved, but: ${msg}` : msg });
      }
    })();
  }

  return (
    <main className="mx-auto flex max-w-[520px] flex-col gap-8 px-5 py-12">
      <header className="flex items-center gap-3">
        <Mark className="size-10" />
        <div>
          <h1 className="font-display text-title font-bold">Scrollback</h1>
          <p className="text-meta text-muted-foreground">Save from the feed — actually remember it.</p>
        </div>
      </header>

      <form onSubmit={(e) => connect(e, true)} className="flex flex-col gap-5 rounded-2xl border bg-card p-5 shadow-card">
        <h2 className="font-display text-heading font-semibold">Connect your Scrollback</h2>
        <label className="flex flex-col gap-1.5">
          <span className="text-[14px] font-semibold">Address</span>
          <input className={FIELD} value={server} onChange={(e) => setServer(e.target.value)} autoFocus={!saved.server}
            placeholder="https://reels.example.com" spellCheck={false} autoComplete="url" inputMode="url" />
          <span className="text-meta text-muted-foreground">Where you open Scrollback, e.g. <code>http://localhost:47613</code>.</span>
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-[14px] font-semibold">Access token</span>
          <span className="relative">
            <input className={`${FIELD} pr-16`} value={token} onChange={(e) => setToken(e.target.value)}
              type={showToken ? "text" : "password"} autoComplete="off" spellCheck={false} placeholder="sbp_…"
              aria-describedby="token-help" />
            <button type="button" onClick={() => setShowToken((v) => !v)}
              className="absolute inset-y-1 right-1 rounded-lg px-2.5 text-meta font-semibold text-muted-foreground hover:bg-muted">
              {showToken ? "Hide" : "Show"}
            </button>
          </span>
          <span id="token-help" className="text-meta text-muted-foreground">
            A personal access token from Scrollback → Settings → Account (starts with <code>sbp_</code>). The owner's
            access code also works. Stored only in this browser.
            {tokenKind(token) === "access-code" && <> <b className="font-semibold">This looks like the owner's access code.</b></>}
          </span>
        </label>

        {waiting.length > 0 && status.state !== "ok" && (
          <p role="status" className="flex items-start gap-2 rounded-xl bg-marker-soft px-3 py-2.5 text-[14px] leading-5">
            <AlertIcon />
            <span>
              {waiting.length} save{waiting.length === 1 ? " is" : "s are"} waiting on this device.{" "}
              {waiting.some((i) => i.blocked === "auth")
                ? "Scrollback didn't accept the access token — paste a new one and press Save & connect; they'll upload then."
                : waiting.some((i) => i.blocked === "setup")
                  ? "Press Save & connect and they'll upload."
                  : "They'll upload when Scrollback is reachable."}
            </span>
          </p>
        )}
        {status.state === "ok" && (
          <p role="status" className="flex items-center gap-2 rounded-xl bg-success/12 px-3 py-2.5 text-[14px] font-medium text-success">
            <CheckIcon /> {status.message}
          </p>
        )}
        {status.state === "error" && (
          <p role="alert" className="flex items-start gap-2 rounded-xl bg-destructive/10 px-3 py-2.5 text-[14px] leading-5 text-destructive">
            <AlertIcon /> {status.message}
          </p>
        )}

        <div className="flex gap-2">
          <Button type="submit" disabled={status.state === "checking"} className="flex-1">
            {status.state === "checking" ? <><Spinner /> Checking…</> : "Save & connect"}
          </Button>
          <Button type="button" variant="secondary" disabled={status.state === "checking"} onClick={() => connect(null, false)}>
            Test connection
          </Button>
        </div>
        <p className="text-meta text-muted-foreground">
          Your browser will ask to let the extension reach this address. That's the only site it gets access to.
        </p>
      </form>

      <section className="flex flex-col gap-2.5 px-1 text-[14px] leading-6 text-muted-foreground">
        <h2 className="font-display text-heading font-semibold text-foreground">Ways to save</h2>
        <p><b className="text-foreground">Toolbar button</b> — add a note, press Enter.</p>
        <p><b className="text-foreground">Right-click</b> a page, link, image or selected text → “Save … to Scrollback”.</p>
        <p>
          <b className="text-foreground">Shortcut</b> —{" "}
          {shortcut ? <kbd className="rounded-md bg-muted px-1.5 py-0.5 font-semibold text-foreground">{shortcut}</kbd> : "not set"}{" "}
          saves the current page. Change it at{" "}
          {import.meta.env.FIREFOX
            ? <>about:addons → ⚙ → Manage Extension Shortcuts.</>
            : <button className="font-semibold text-brand-ink underline underline-offset-2"
                onClick={() => browser.tabs.create({ url: "chrome://extensions/shortcuts" })}>chrome://extensions/shortcuts</button>}
        </p>
      </section>
    </main>
  );
}
