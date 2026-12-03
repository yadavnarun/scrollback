/**
 * Promise-based replacements for window.confirm / window.prompt, styled as Scrollback AlertDialogs.
 *
 *   if (await confirmDialog({ title: "Delete this save?", body: "It goes for good.", confirm: "Delete", danger: true })) …
 *   const name = await promptDialog({ title: "Rename topic", value: topic.name, confirm: "Rename" }); // null = cancelled
 *
 * <ConfirmHost/> is mounted once in main.tsx. Focus returns to whatever was focused before the dialog opened.
 */
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Input } from "./ui/input";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "./ui/alert-dialog";
import { buttonVariants } from "./ui/button";

type Req = {
  kind: "confirm" | "prompt"; title: string; body?: string; confirm?: string; cancel?: string; danger?: boolean;
  value?: string; placeholder?: string; label?: string; resolve: (v: unknown) => void;
};

let current: Req | null = null;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

function open(r: Omit<Req, "resolve">) {
  current?.resolve(r.kind === "prompt" ? null : false); // only one at a time
  return new Promise<unknown>((resolve) => { current = { ...r, resolve }; emit(); });
}

export type ConfirmOptions = { title: string; body?: string; confirm?: string; cancel?: string; danger?: boolean };

/** Ask before something destructive or surprising. Resolves true when confirmed. */
export const confirmDialog = (o: ConfirmOptions) => open({ kind: "confirm", ...o }) as Promise<boolean>;

/** Ask for one line of text (rename, new name). Resolves the trimmed text, or null when cancelled/empty. */
export const promptDialog = (o: ConfirmOptions & { value?: string; placeholder?: string; label?: string }) =>
  open({ kind: "prompt", ...o }) as Promise<string | null>;

export function ConfirmHost() {
  const req = useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => current);
  const [text, setText] = useState("");
  const [shown, setShown] = useState<Req | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (req) { setShown(req); setText(req.value ?? ""); } }, [req]);

  const settle = (ok: boolean) => {
    if (!req) return;
    const v = req.kind === "prompt" ? (ok && text.trim() ? text.trim() : null) : ok;
    req.resolve(v);
    current = null; emit();
  };
  const r = req ?? shown; // keep the content during the exit animation
  if (!r) return null;
  return (
    <AlertDialog open={!!req} onOpenChange={(o) => { if (!o) settle(false); }}>
      <AlertDialogContent onOpenAutoFocus={(e) => { if (r.kind === "prompt") { e.preventDefault(); input.current?.focus(); input.current?.select(); } }}>
        <AlertDialogHeader>
          <AlertDialogTitle>{r.title}</AlertDialogTitle>
          {r.body ? <AlertDialogDescription>{r.body}</AlertDialogDescription> : <AlertDialogDescription className="sr-only">{r.title}</AlertDialogDescription>}
        </AlertDialogHeader>
        {r.kind === "prompt" && (
          <form onSubmit={(e) => { e.preventDefault(); settle(true); }}>
            <Input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder={r.placeholder} aria-label={r.label ?? r.title} maxLength={80} enterKeyHint="done" />
          </form>
        )}
        <AlertDialogFooter>
          <AlertDialogCancel onClick={() => settle(false)}>{r.cancel ?? "Cancel"}</AlertDialogCancel>
          <AlertDialogAction onClick={(e) => { if (r.kind === "prompt" && !text.trim()) { e.preventDefault(); return; } settle(true); }}
            className={r.danger ? buttonVariants({ variant: "destructive" }) : undefined}>
            {r.confirm ?? "OK"}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
