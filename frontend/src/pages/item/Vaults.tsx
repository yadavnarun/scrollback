/** Item page › "In vaults": which of your vaults hold this save, each shared vault's "why we saved this" note
 *  (everyone in that vault sees it), and adding / removing it (PUT /api/reels/{id}/vaults). Viewers read only. */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { PencilLine } from "lucide-react";
import { chipVariants, Sheet, SheetHeading, toast } from "@/components/kit";
import { VaultDot } from "@/components/vaults";
import { Button } from "@/components/ui/button";
import { langOf } from "@/lib/item";
import { timeAgo } from "@/lib/util";
import { cn } from "@/lib/utils";
import { buzz } from "@/lib/ux";
import { atLeast, editableVaults, vaultName, vaultsApi, type VaultRef, type VaultSummary } from "@/lib/vaults";
import { errorText } from "@/lib/query";

export function InVaults({ reelId, refs, mine, onChange, onDeleted }: {
  reelId: number;
  /** the vaults holding it that you're in */
  refs: VaultRef[];
  /** all your vaults (from /api/me) */
  mine: VaultSummary[];
  onChange: (refs: VaultRef[]) => void;
  onDeleted: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const editable = editableVaults(mine);
  return (
    <section aria-labelledby="in-vaults">
      <div className="mt-9 mb-2.5 flex items-baseline gap-2">
        <h2 id="in-vaults" className="font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">In vaults</h2>
        <span className="tabular text-meta font-semibold text-subtle-foreground">{refs.length}</span>
      </div>
      <ul className="-mx-(--gutter)">
        {refs.map((v) => <VaultRow key={v.id} reelId={reelId} v={v} onNote={(note) => onChange(refs.map((x) => (x.id === v.id ? { ...x, note } : x)))} />)}
      </ul>
      {editable.length > 0 && (
        <button type="button" onClick={() => setEditing(true)} className={cn(chipVariants({ tone: "ghost" }), "mt-2")}>
          <PencilLine />{editable.length > 1 ? "Add to a vault or remove" : "Change"}
        </button>
      )}
      {editing && <VaultsSheet reelId={reelId} refs={refs} editable={editable} onClose={() => setEditing(false)}
        onSaved={(r) => { setEditing(false); if (r.deleted) onDeleted(); else onChange(r.vaults); }} />}
    </section>
  );
}

const ROW = "relative px-(--gutter) py-3 [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+22px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

function VaultRow({ reelId, v, onNote }: { reelId: number; v: VaultRef; onNote: (note: string | null) => void }) {
  const shared = v.kind === "shared";
  const canNote = shared && atLeast(v.role, "editor");
  return (
    <li className={ROW}>
      <div className="flex min-h-7 items-center gap-2.5">
        <VaultDot vault={v} />
        {shared ? <Link to={`/vaults/${v.id}`} className="relative min-w-0 truncate text-[15px] font-semibold after:absolute after:-inset-y-2.5 after:-inset-x-1 after:content-[''] hover:underline hover:underline-offset-2">{v.name}</Link>
          : <span className="min-w-0 truncate text-[15px] font-semibold">{vaultName(v)}</span>}
        <span className="ml-auto flex-none text-meta text-subtle-foreground">
          {v.role === "viewer" ? "view only · " : ""}added {timeAgo(v.added_at)}
        </span>
      </div>
      {shared && (canNote ? <VaultNote reelId={reelId} v={v} onSaved={onNote} />
        : v.note ? <p lang={langOf(v.note)} className="mt-1.5 ml-5 font-serif text-[15.5px] leading-6 text-foreground/85 text-pretty">“{v.note}”</p> : null)}
    </li>
  );
}

/** The vault-wide "why we saved this": autosaves; every member of the vault reads it. */
function VaultNote({ reelId, v, onSaved }: { reelId: number; v: VaultRef; onSaved: (note: string | null) => void }) {
  const [text, setText] = useState(v.note ?? "");
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const saved = useRef(v.note ?? "");
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (text === saved.current) return;
    setState("saving");
    const t = setTimeout(async () => {
      try { const r = await vaultsApi.setItemNote(v.id, reelId, text); saved.current = text; onSaved(r.note); setState("saved"); }
      catch (e) { setState("idle"); toast(`Couldn't save the note. ${errorText(e) ?? ""}`.trim()); }
    }, 900);
    return () => clearTimeout(t);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const el = area.current; if (el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; } }, [text]);
  const id = `vnote-${v.id}`;
  return (
    <div className="mt-2 ml-5">
      <label htmlFor={id} className="sr-only">Why we saved this, for {v.name}</label>
      <textarea id={id} ref={area} rows={1} value={text} onChange={(e) => setText(e.target.value)} lang={langOf(text)}
        placeholder="Why we saved this — the whole vault sees it"
        className="flex min-h-11 w-full resize-none rounded-xl border border-input bg-card px-3 py-2.5 font-serif text-[15.5px] leading-6 outline-none placeholder:font-sans placeholder:text-[14px] placeholder:text-subtle-foreground focus-visible:border-primary/70 focus-visible:ring-[3px] focus-visible:ring-primary/20" />
      <div className="mt-1 h-4 text-meta font-medium text-subtle-foreground" aria-live="polite">{state === "saving" ? "Saving…" : state === "saved" ? "Saved for everyone in the vault" : ""}</div>
    </div>
  );
}

function VaultsSheet({ reelId, refs, editable, onClose, onSaved }: {
  reelId: number; refs: VaultRef[]; editable: VaultSummary[]; onClose: () => void;
  onSaved: (r: { deleted: boolean; vaults: VaultRef[] }) => void;
}) {
  const editableIds = new Set(editable.map((v) => v.id));
  const [picked, setPicked] = useState<number[]>(() => refs.filter((r) => editableIds.has(r.id)).map((r) => r.id));
  const [busy, setBusy] = useState(false);
  const viewOnly = refs.filter((r) => !editableIds.has(r.id));
  const leavesNothing = picked.length === 0 && viewOnly.length === 0;
  async function save() {
    setBusy(true);
    try {
      const r = await vaultsApi.setReelVaults(reelId, picked);
      buzz(8);
      toast(r.deleted ? "Deleted — it isn't in any vault now" : "Vaults updated");
      onSaved(r);
    } catch (e) { toast(`Couldn't change the vaults. ${errorText(e) ?? ""}`.trim()); setBusy(false); }
  }
  return (
    <Sheet onClose={onClose} label="Keep this save in…" desktop="dialog">
      <SheetHeading>Keep this save in…</SheetHeading>
      <p className="-mt-1 mb-3 text-sm text-muted-foreground text-pretty">Adding it is instant — it isn't processed again. Vaults you only view aren't listed.</p>
      <div role="group" aria-label="Vaults">
        {editable.map((v) => {
          const on = picked.includes(v.id);
          return (
            <label key={v.id} className="flex min-h-[52px] cursor-pointer items-center gap-3.5 border-border py-1.5 [&+&]:border-t">
              <input type="checkbox" checked={on} onChange={() => setPicked((p) => (on ? p.filter((x) => x !== v.id) : [...p, v.id]))}
                className="size-5 flex-none accent-[var(--foreground)]" />
              <VaultDot vault={v} />
              <span className="min-w-0 flex-1 truncate text-[15.5px] font-semibold">{vaultName(v)}</span>
            </label>
          );
        })}
      </div>
      {leavesNothing && <p role="alert" className="mt-3 text-sm font-medium text-destructive">In no vault, it's deleted for good — with its key points and notes.</p>}
      <div className="mt-5 flex gap-2">
        <Button variant="ghost" className="flex-1" onClick={onClose}>Cancel</Button>
        <Button variant={leavesNothing ? "destructive" : "default"} className="flex-[1.4]" disabled={busy} onClick={save}>{leavesNothing ? "Delete it" : "Save"}</Button>
      </div>
    </Sheet>
  );
}
