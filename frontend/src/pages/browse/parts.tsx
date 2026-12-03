/** Small pieces shared by the Browse tabs. (Glyph and CitationSheet live in the kit.) */
import type { ReactNode } from "react";
import { ChevronRight, Search, X } from "lucide-react";
import { ErrorState, IconButton } from "@/components/kit";

/** "2026-11" → { label: "November 2026", month: "November", year: 2026, from, to } */
export function monthInfo(month: string) {
  const [y, mo] = month.split("-").map(Number);
  const from = `${month}-01`;
  const to = new Date(Date.UTC(y, mo, 0)).toISOString().slice(0, 10);
  const d = new Date(y, mo - 1, 1);
  return {
    label: d.toLocaleDateString("en-GB", { month: "long", year: "numeric" }),
    name: d.toLocaleDateString("en-GB", { month: "long" }),
    year: y, from, to,
  };
}

/** A quiet in-page filter box (topics, tags, creators). */
export function FilterBox({ value, onChange, label, icon }: { value: string; onChange: (v: string) => void; label: string; icon?: ReactNode }) {
  return (
    <div className="relative flex h-11 items-center rounded-xl bg-muted pl-3.5 transition-shadow focus-within:shadow-[0_0_0_2px_var(--ring)]">
      <span className="text-subtle-foreground [&_svg]:size-[18px]">{icon ?? <Search />}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={label} aria-label={label}
        autoCapitalize="none" autoCorrect="off" spellCheck={false}
        className="h-full min-w-0 flex-1 bg-transparent px-2.5 text-base outline-none placeholder:text-subtle-foreground" />
      {value && <IconButton label="Clear filter" className="size-11" onClick={() => onChange("")}><X className="size-[18px]" /></IconButton>}
    </div>
  );
}

/** Row container for browse lists: full-bleed, hairline between rows inset past the leading tile. */
export const ROW = "group/r relative flex min-h-16 items-center gap-3.5 px-(--gutter) py-2.5 transition-colors duration-150 hover:bg-muted/40 active:bg-muted/70 " +
  "[&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+54px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

export function RowEnd({ n }: { n?: number }) {
  return (
    <span className="ml-auto flex flex-none items-center gap-1 pl-2 text-subtle-foreground">
      {n !== undefined && <span className="tabular text-sm font-semibold text-muted-foreground">{n}</span>}
      <ChevronRight className="size-4 opacity-70 transition-transform duration-150 group-hover/r:translate-x-0.5" />
    </span>
  );
}

/** Proportion bar (share of the largest). Decorative: the number is printed beside it. */
export function Share({ n, max }: { n: number; max: number }) {
  return (
    <span aria-hidden className="mt-1.5 block h-[3px] w-full max-w-40 overflow-hidden rounded-full bg-muted">
      <span className="block h-full rounded-full bg-(--kh,var(--subtle-foreground)) opacity-80" style={{ width: `${Math.max(6, (n / max) * 100)}%` }} />
    </span>
  );
}

/** A tab whose data couldn't load (and nothing cached): offline / Mac unreachable / server copy, with a retry. */
export function TabError({ error, retry }: { error: unknown; retry: () => void }) {
  return <ErrorState error={error} onRetry={retry} className="py-10" />;
}

/** Hollow dashed dot for "suggested" counts: suggestions are AI guesses (like the dashed suggested chip), not coral alerts. */
export function SuggestedDot() {
  return <i aria-hidden className="size-2 flex-none rounded-full border-[1.5px] border-dashed border-foreground/55" />;
}
