import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ClipboardPaste, FileUp, FolderInput } from "lucide-react";
import { api, ApiError, type ShareReply } from "../lib/api";
import { UPLOAD_ACCEPT } from "../lib/files";
import { useScope } from "../lib/scope";
import { defaultVaults, loadLastVaults, rememberVaults, savedToMessage } from "../lib/vaults";
import { useMe, VaultPicker } from "./vaults";
import { isUnreachable, type Pending } from "../lib/outbox";
import { extractShareUrl } from "../lib/util";
import { buzz } from "../lib/ux";
import { useOutbox } from "../state/outbox";
import { Sheet, SheetHeading, toast } from "./kit";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { ServerName } from "../lib/deployment";

/** The first http(s) link in a pasted sentence ("Watch this https://…"), else the text itself. */
export function pickLink(text: string): string {
  const t = text.trim();
  const ig = extractShareUrl({ url: null, text: t, title: null });
  if (ig && ig !== t) return ig;
  return t.match(/https?:\/\/\S+/i)?.[0].replace(/[).,;!?'"»]+$/, "") ?? t;
}

/** Does this look like something we can save? (a URL, or a bare domain/path like "example.com/x") */
export function looksLikeLink(text: string): boolean {
  const t = text.trim();
  if (/^https?:\/\/\S+\.\S+/i.test(t)) return true;
  return /^[\w-]+(\.[\w-]+)+(\/\S*)?$/i.test(t);
}

/** In-app way to save a link or an image (useful on desktop, or for links copied from elsewhere).
 *  A bottom sheet on phones and tablets, a centred dialog on desktop. */
export function AddSheet({ onClose }: { onClose: () => void }) {
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);   // about the link field
  const [fileError, setFileError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const nav = useNavigate();
  const outbox = useOutbox();
  const qc = useQueryClient();
  // Save to: the vault you're looking at (if you can add to it), else the set you saved into last time.
  const me = useMe();
  const scope = useScope();
  const vaults = me.data?.vaults;
  const [picked, setPicked] = useState<number[] | null>(null);
  const into = picked ?? defaultVaults(vaults, { last: loadLastVaults(), scope, personalId: me.data?.personal_vault_id });
  const sendVaults = vaults && vaults.length > 1 ? into : undefined; // one-vault installs send nothing new

  /** Save now; if the Mac can't be reached, keep it in the phone outbox (it syncs by itself, like a share). */
  async function run(p: Promise<ShareReply>, offline: Pending, setErr: (m: string | null) => void) {
    setBusy(true); setError(null); setFileError(null);
    try {
      const r = await p;
      buzz(10);
      if (sendVaults) { rememberVaults(sendVaults); qc.invalidateQueries({ queryKey: ["me"] }); }
      const msg = savedToMessage(r.vault_ids ?? sendVaults ?? [], vaults, r);
      if (msg !== "Saved") toast(msg);
      onClose(); nav(`/reels/${r.id}`);
    } catch (e: unknown) {
      if (e instanceof ApiError && !isUnreachable(e.status)) {
        // 413 too large / 415 a type it doesn't take: the server's own words say what the limit or the choices are
        setErr(e.status === 422 ? "That doesn't look like a link Scrollback can open." : e.message);
        return;
      }
      try { await outbox.queue(offline); buzz(10); toast("Saved on this phone — it'll sync"); onClose(); }
      catch { setErr(`${ServerName()} can't be reached and this couldn't be kept on the phone — try again in a moment.`); }
    } finally { setBusy(false); }
  }

  function submit() {
    const t = pickLink(link);
    if (!t) return;
    if (!looksLikeLink(t)) { setError("That doesn't look like a link. Paste the whole address, like https://…"); return; }
    if (t !== link) setLink(t);
    run(api.share(t, undefined, sendVaults), { text: t, vaults: sendVaults }, setError);
  }

  const canPaste = typeof navigator !== "undefined" && !!navigator.clipboard?.readText;
  async function paste() {
    try {
      const t = pickLink(await navigator.clipboard.readText());
      if (t) { setLink(t); setError(null); } else setError("Nothing to paste — copy a link first.");
    } catch { setError("Couldn't read the clipboard — long-press the box to paste."); }
  }

  return (
    <Sheet onClose={onClose} label="Save something" desktop="dialog">
      <SheetHeading>Save something</SheetHeading>
      <p className="mb-5 text-[15px] text-muted-foreground">A reel, video, post, thread, page or PDF. It'll be understood and filed for you.</p>
      <form className="flex gap-2" noValidate onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <Input autoFocus placeholder="Paste any link" aria-label="Link to save" aria-invalid={!!error || undefined}
          aria-describedby={error ? "add-link-error" : undefined}
          value={link} onChange={(e) => { setLink(e.target.value); if (error) setError(null); }} inputMode="url" enterKeyHint="go" />
        {!link.trim() && canPaste ? (
          <Button type="button" variant="secondary" className="h-12" onClick={paste}><ClipboardPaste />Paste</Button>
        ) : <Button className="h-12 px-5" disabled={!link.trim() || busy}>Save</Button>}
      </form>
      {error && <p id="add-link-error" role="alert" className="mt-2 text-sm font-medium text-destructive">{error}</p>}
      <VaultPicker className="mt-4" vaults={vaults} value={into} onChange={setPicked} disabled={busy} />
      <div className="my-4 flex items-center gap-3 text-meta font-medium text-subtle-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">or</div>
      <input ref={file} type="file" accept={UPLOAD_ACCEPT} hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) run(api.upload(f, undefined, sendVaults), { file: f, filename: f.name, vaults: sendVaults }, setFileError); }} />
      <button type="button" disabled={busy} onClick={() => file.current?.click()}
        className="flex w-full items-center gap-3.5 rounded-2xl border border-dashed border-foreground/20 p-4 text-left press hover:bg-muted/60 active:bg-muted disabled:opacity-45">
        <span className="grid size-11 flex-none place-items-center rounded-xl bg-t-mint/16 text-[color-mix(in_oklab,var(--t-mint)_58%,var(--foreground))]"><FileUp className="size-[22px]" /></span>
        <span className="min-w-0">
          <span className="block font-semibold">Choose a file</span>
          <span className="block text-meta text-muted-foreground">Screenshots, screen recordings, PDFs and documents, podcasts and audio</span>
        </span>
      </button>
      {fileError && <p role="alert" className="mt-3 text-sm font-medium text-destructive">{fileError}</p>}
      <button type="button" disabled={busy} onClick={() => { onClose(); nav("/import"); }}
        className="mt-3 flex h-11 w-full items-center justify-center gap-2 rounded-xl text-sm font-semibold text-muted-foreground press hover:bg-muted/60 hover:text-foreground">
        <FolderInput className="size-[18px]" />Import many… <span className="font-normal">bookmarks, Instagram saves, playlists</span>
      </button>
    </Sheet>
  );
}
