import { useEffect, useRef, useState } from "react";
import { ScrollbackError, type Client, type SaveResult } from "@/utils/api";
import { displayUrl, isSaveable } from "@/utils/url";
import { AlertIcon, ArrowIcon, Button, GearIcon, Spinner, Wordmark } from "@/components/ui";

export type PageInfo = { title: string; url: string; favIconUrl?: string };

type Phase =
  | { name: "loading" }
  | { name: "setup"; error: ScrollbackError }
  | { name: "ready"; client: Client; error?: ScrollbackError }
  | { name: "saving"; client: Client }
  | { name: "done"; result: SaveResult };

/** Props instead of globals so the popup can be rendered in a plain page for screenshots/previews. */
export function Popup({ page, getClient, openOptions }: {
  page: PageInfo; getClient: () => Promise<Client>; openOptions: () => void;
}) {
  const [phase, setPhase] = useState<Phase>({ name: "loading" });
  const [note, setNote] = useState("");
  const noteRef = useRef<HTMLTextAreaElement>(null);
  const saveable = isSaveable(page.url);

  useEffect(() => {
    getClient()
      .then((client) => setPhase({ name: "ready", client }))
      .catch((e) => setPhase({ name: "setup", error: asError(e) }));
  }, [getClient]);

  useEffect(() => { if (phase.name === "ready") noteRef.current?.focus(); }, [phase.name]);

  async function save() {
    if (phase.name !== "ready" || !saveable) return;
    const { client } = phase;
    setPhase({ name: "saving", client });
    try {
      setPhase({ name: "done", result: await client.saveLink(page.url, note) });
    } catch (e) {
      const error = asError(e);
      if (error.code === "unauthorized" || error.code === "no_permission") setPhase({ name: "setup", error });
      else setPhase({ name: "ready", client, error });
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
      {phase.name === "setup" && <Setup error={phase.error} openOptions={openOptions} />}
      {phase.name === "done" && <Saved result={phase.result} />}
      {(phase.name === "ready" || phase.name === "saving") && (
        <>
          <PageCard page={page} />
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
          {phase.name === "ready" && phase.error && <ErrorNote error={phase.error} openOptions={openOptions} />}
          <Button onClick={save} disabled={!saveable || phase.name === "saving"} className="w-full">
            {phase.name === "saving" ? <><Spinner /> Saving…</> : <>Save to Scrollback
              <kbd className="ml-1 rounded-md bg-black/10 px-1.5 py-px font-sans text-[12px] font-semibold">↵</kbd></>}
          </Button>
        </>
      )}
    </main>
  );
}

function PageCard({ page }: { page: PageInfo }) {
  const [iconOk, setIconOk] = useState(!!page.favIconUrl);
  const host = displayUrl(page.url);
  return (
    <section className="flex items-start gap-3 rounded-2xl border bg-card p-3 shadow-card">
      <span className="grid size-9 shrink-0 place-items-center overflow-hidden rounded-[10px] bg-muted">
        {iconOk
          ? <img src={page.favIconUrl} alt="" className="size-5" onError={() => setIconOk(false)} />
          : <span className="font-display text-[15px] font-bold text-muted-foreground uppercase">{host.charAt(0) || "?"}</span>}
      </span>
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 font-display text-[15px] leading-5 font-semibold tracking-[-0.01em]">
          {page.title || host || "Untitled page"}
        </span>
        <span className="mt-0.5 block truncate text-meta text-muted-foreground" title={page.url}>{host}</span>
      </span>
    </section>
  );
}

function ErrorNote({ error, openOptions }: { error: ScrollbackError; openOptions: () => void }) {
  const fixInSettings = error.code === "unreachable";
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-xl bg-destructive/10 px-3 py-2.5 text-[14px] leading-5 text-destructive">
      <AlertIcon />
      <span className="flex-1">
        {error.message}
        {fixInSettings && <> <button onClick={openOptions} className="font-semibold underline underline-offset-2">Check settings</button></>}
      </span>
    </div>
  );
}

function Setup({ error, openOptions }: { error: ScrollbackError; openOptions: () => void }) {
  const copy = {
    not_configured: ["Connect your Scrollback", "Add your Scrollback address and access code once — then save anything in a click."],
    no_permission: ["One more step", `${error.message} Scrollback only asks for your own server, nothing else.`],
    unauthorized: ["Wrong access code", "Scrollback didn't accept the access code. Update it in settings (it's APP_TOKEN in backend/.env)."],
  }[error.code as "not_configured"] ?? ["Something's off", error.message];
  return (
    <section className="flex animate-rise flex-col items-start gap-3 rounded-2xl border bg-card p-4 shadow-card">
      <h1 className="font-display text-heading font-semibold">{copy[0]}</h1>
      <p className="text-[14px] leading-5 text-muted-foreground">{copy[1]}</p>
      <Button onClick={openOptions} className="mt-1 w-full">Open settings</Button>
    </section>
  );
}

function Saved({ result }: { result: SaveResult }) {
  const [title, sub] =
    result.kind === "following"
      ? [`Following @${result.handle}`, result.already ? "You already follow them." : "Their new posts will land in Scrollback."]
      : result.kind === "duplicate" ? ["Already saved", "It's in your library from before — nothing lost."]
      : ["Saved.", "Key points will be ready in a minute or two."];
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

const asError = (e: unknown) => (e instanceof ScrollbackError ? e : new ScrollbackError("server", "Something went wrong. Try again."));
