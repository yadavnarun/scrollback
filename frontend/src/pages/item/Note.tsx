import { useEffect, useRef, useState } from "react";
import { Lock, PenLine } from "lucide-react";
import { api } from "../../lib/api";
import { langOf } from "../../lib/item";
import { smooth } from "../../lib/ux";

/* A draft is also kept in sessionStorage on every keystroke: a reload or a cross-document navigation inside the
 * 0.9s debounce can't always get its keepalive request out, but the draft survives and is saved on the next load. */
const draftKey = (id: number) => `scrollback.note.${id}`;
const readDraft = (id: number): string | null => { try { return sessionStorage.getItem(draftKey(id)); } catch { return null; } };
const writeDraft = (id: number, v: string | null) => {
  try { if (v == null) sessionStorage.removeItem(draftKey(id)); else sessionStorage.setItem(draftKey(id), v); } catch { /* private mode */ }
};

/** "Why I saved this": a quiet row until used; autosaves as you type and on leaving the page. */
/** `private`: the save is in a shared vault — say plainly that this note is still only yours. */
export function NoteField({ id, initial, onSaved, private: priv = false }: { id: number; initial: string; onSaved?: () => void; private?: boolean }) {
  const [v, setV] = useState(() => readDraft(id) ?? initial);
  const [open, setOpen] = useState(() => !!(readDraft(id) ?? initial));
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const saved = useRef(initial);
  const latest = useRef(initial);
  latest.current = v;
  const area = useRef<HTMLTextAreaElement>(null);
  // Leaving the page or switching apps mid-typing must not lose the note.
  useEffect(() => {
    const flush = () => {
      if (latest.current === saved.current) return;
      saved.current = latest.current;
      writeDraft(id, latest.current); // cleared once a normal save confirms it
      fetch(`/api/reels/${id}`, { method: "PATCH", keepalive: true, credentials: "include",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note: latest.current }) });
    };
    const onHide = () => document.visibilityState === "hidden" && flush();
    document.addEventListener("visibilitychange", onHide);
    addEventListener("pagehide", flush);
    addEventListener("beforeunload", flush);
    return () => {
      document.removeEventListener("visibilitychange", onHide); removeEventListener("pagehide", flush); removeEventListener("beforeunload", flush); flush();
    };
  }, [id]);
  useEffect(() => {
    if (v === saved.current) { if (readDraft(id) === v && v === initial) writeDraft(id, null); return; }
    writeDraft(id, v);
    setState("saving");
    const t = setTimeout(async () => {
      try { await api.patchReel(id, { note: v }); saved.current = v; writeDraft(id, null); setState("saved"); onSaved?.(); }
      catch { setState("idle"); /* keep text (and the draft); retry on next edit or load */ }
    }, 900);
    return () => clearTimeout(t);
  }, [v, id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = area.current;
    if (el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; }
  }, [v, open]);

  if (!open) {
    return (
      <button type="button" onClick={() => {
          setOpen(true);
          // Bring the whole field above the tab bar / keyboard, not just its first line.
          requestAnimationFrame(() => { area.current?.focus({ preventScroll: true }); area.current?.scrollIntoView({ block: "center", behavior: smooth() }); });
        }}
        className="mt-9 flex min-h-[56px] w-full items-center gap-3 rounded-2xl border border-dashed border-input px-4 text-left press hover:border-subtle-foreground hover:bg-muted/40">
        <PenLine className="size-[18px] flex-none text-muted-foreground" />
        <span className="flex-1">
          <span className="block text-[15px] font-semibold">Why I saved this</span>
          <span className="block text-meta text-muted-foreground">{priv ? <><Lock className="mr-1 inline size-3 align-[-1px]" />Only you can see this — it's searchable</> : "A line for future you — it's searchable"}</span>
        </span>
      </button>
    );
  }
  return (
    <section aria-label="Your note">
      <div className="mt-9 mb-2.5 flex items-baseline gap-2">
        <h2 className="font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">Why I saved this</h2>
        {priv && <span className="inline-flex items-center gap-1 text-meta font-semibold text-muted-foreground"><Lock className="size-3" />Only you can see this</span>}
        <span className="ml-auto text-meta font-medium text-subtle-foreground" aria-live="polite">
          {state === "saving" ? "Saving…" : state === "saved" ? "Saved" : "Saves as you type"}
        </span>
      </div>
      <textarea ref={area} rows={2} lang={langOf(v)} placeholder="Why did you save this? What will you do with it?"
        value={v} onChange={(e) => setV(e.target.value)} onBlur={() => !v.trim() && setOpen(false)}
        className="flex min-h-[84px] w-full resize-none rounded-xl border border-input bg-card px-3.5 py-3 font-serif text-base leading-[25px] transition-[border-color,box-shadow] outline-none placeholder:font-sans placeholder:text-subtle-foreground focus-visible:border-primary/70 focus-visible:ring-[3px] focus-visible:ring-primary/20 [&:lang(hi)]:leading-[30px]" />
    </section>
  );
}
