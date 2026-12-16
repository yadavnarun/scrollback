import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Check, ClipboardPaste, FlaskConical, KeyRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { pickLink } from "@/components/AddSheet";
import { Aside, errorText, useApi } from "@/components/kit";
import { ModelProgress, NotifyWhenReady, useModelStatus } from "@/components/getting-ready";
import { useAddSample } from "@/components/sample";
import { modelsPending } from "@/lib/models";
import { isInstagramLink } from "@/lib/share";
import { buzz } from "@/lib/ux";
import { StepHead } from "./parts";
import { useMe, VaultChips, VaultPicker } from "@/components/vaults";
import { useScope } from "@/lib/scope";
import { defaultVaults, loadLastVaults, rememberVaults } from "@/lib/vaults";

export type FirstSave = { id: number; duplicate: boolean; retried?: boolean; vault_ids?: number[] };

/** Step 3 — make the first save right here (same call as the Save sheet: `api.share`). */
export function TryIt({ saved, onSaved }: { saved: FirstSave | null; onSaved: (s: FirstSave) => void }) {
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canPaste = typeof navigator !== "undefined" && !!navigator.clipboard?.readText;
  // Just joined a shared vault from an invite? Its scope is selected, so the first save goes there by default.
  const me = useMe();
  const scope = useScope();
  const vaults = me.data?.vaults;
  const [picked, setPicked] = useState<number[] | null>(null);
  const into = picked ?? defaultVaults(vaults, { last: loadLastVaults(), scope, personalId: me.data?.personal_vault_id });
  const sendVaults = vaults && vaults.length > 1 ? into : undefined;
  // Instagram rarely hands over a reel without a login: warn the owner before the first save fails on it.
  const settings = useApi(["settings"], () => api.settings());
  const owner = me.data ? me.data.user.role === "owner" : false;
  const needsCookies = owner && settings.data?.cookies_uploaded === false && isInstagramLink(link);
  const models = useModelStatus();
  const waiting = modelsPending(models);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const text = link.trim();
    if (!text) return;
    setBusy(true); setError(null);
    try {
      const r = await api.share(pickLink(text), undefined, sendVaults);
      buzz([10, 40, 14]);
      if (sendVaults) rememberVaults(sendVaults);
      onSaved({ id: r.id, duplicate: !!r.duplicate, retried: !!r.duplicate && (r.retried ?? r.previous_status === "failed"), vault_ids: r.vault_ids });
    } catch (err) { setError(errorText(err) || "Couldn't save that."); } finally { setBusy(false); }
  }

  async function paste() {
    try {
      const t = await navigator.clipboard.readText();
      const u = pickLink(t);
      if (u) { setLink(u); setError(null); } else setError("Nothing to paste. Copy a link first.");
    } catch { setError("Couldn't read the clipboard. Long-press the box to paste."); }
  }

  if (saved) return (
    <div>
      <StepHead eyebrow="Try it" title={saved.duplicate ? "Already in your library" : "Saved. It's being understood."}>
        {saved.retried ? "You'd saved it before and it didn't work then, so it's being tried again now."
          : saved.duplicate
          ? "You'd saved that one before, so nothing new was added."
          : waiting
          ? "Scrollback is still downloading its models (once, on the first run), so this save waits for them and then carries on by itself. You don't need to wait."
          : "Scrollback is watching or reading it now. Most saves take under a minute. You don't need to wait."}
      </StepHead>
      <div className="flex items-center gap-3.5 rounded-2xl border border-border bg-card p-4 shadow-card dark:border-transparent">
        <span className="grid size-11 flex-none place-items-center rounded-full bg-success/15 text-success"><Check className="size-5" strokeWidth={2.5} /></span>
        <div className="min-w-0 flex-1">
          <div className="font-display text-[17px] leading-[22px] font-semibold">Your first save</div>
          <div className="truncate text-meta text-muted-foreground">{link || "The link you shared"}</div>
          {vaults && vaults.length > 1 && !!saved.vault_ids?.length && (
            <VaultChips className="mt-2" vaults={vaults.filter((v) => saved.vault_ids!.includes(v.id))} />
          )}
        </div>
        <Button asChild variant="ghost" size="sm"><Link to={`/reels/${saved.id}`}>Open<ArrowUpRight /></Link></Button>
      </div>
      {!saved.duplicate && <ModelProgress status={models} className="mt-3" />}
      {!saved.duplicate && <NotifyWhenReady className="mt-3" />}
    </div>
  );

  return (
    <div>
      <StepHead eyebrow="Try it" title="Make your first save">
        Paste a link to any reel, video, post, thread or article. It'll be understood and filed for you.
      </StepHead>
      <form onSubmit={save} className="flex gap-2">
        <Input placeholder="Paste any link" aria-label="Link to save" inputMode="url" autoComplete="off"
          value={link} onChange={(e) => { setLink(e.target.value); setError(null); }} />
        {!link.trim() && canPaste
          ? <Button type="button" variant="secondary" className="h-12" onClick={paste}><ClipboardPaste />Paste</Button>
          : <Button className="h-12 px-5" disabled={!link.trim() || busy}>{busy ? "Saving…" : "Save"}</Button>}
      </form>
      {error && <p role="alert" className="mt-3 text-sm font-medium text-destructive">{error}</p>}
      {needsCookies && (
        <Aside icon={<KeyRound />} className="mt-4">
          <p role="status">Instagram usually blocks downloads without a login. Upload a cookies.txt from a spare Instagram account
            in <Link to="/settings#instagram" className="font-semibold text-foreground underline decoration-border underline-offset-2">Settings › Instagram</Link> first.</p>
        </Aside>
      )}
      <VaultPicker className="mt-4" vaults={vaults} value={into} onChange={setPicked} disabled={busy} />
      <p className="mt-6 text-meta text-muted-foreground">
        Works with Instagram, YouTube, TikTok, Reddit, X, Bluesky, Hacker News and any web page. Screenshots can be added from the <b className="font-semibold text-foreground">+</b> button later.
      </p>
      <SampleOffer />
    </div>
  );
}

/** No link to hand, or rather look around first: a made-up library to explore (removable in Settings). */
function SampleOffer() {
  const status = useApi(["sample"], () => api.sampleStatus());
  const sample = useAddSample();
  const added = (status.data?.count ?? 0) > 0;
  return (
    <section className="mt-8 border-t border-border pt-6">
      <h2 className="font-display text-heading font-semibold">Or look around first</h2>
      <p className="mt-1.5 text-[15px] leading-6 text-muted-foreground text-pretty">
        Load a small made-up library to see Today, Recall and Ask at work. Each item is marked as a sample, and you can remove them all in Settings.
      </p>
      {added
        ? <p role="status" className="mt-3 flex items-center gap-2 font-semibold"><Check className="size-4 text-success" strokeWidth={3} />Sample library added. It's on Today.</p>
        : <Button variant="secondary" className="mt-3" disabled={sample.busy} onClick={sample.add}>
            <FlaskConical />{sample.busy ? "Adding samples…" : "Explore with a sample library"}
          </Button>}
    </section>
  );
}
