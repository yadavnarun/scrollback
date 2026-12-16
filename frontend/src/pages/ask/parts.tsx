import { VaultDot } from "../../components/vaults";
import { useEffect, useRef, type ReactNode, type Ref } from "react";
import { Link } from "react-router-dom";
import { ArrowUp, ArrowUpRight, Bookmark, BookmarkCheck, Share, CalendarDays, Lightbulb, MessageCircle, Trash2 } from "lucide-react";
import { at, errorText, toast, IconButton, Kbd, SectionLabel, Sheet, SheetHeading, Thumb, topicHue, useKeyboardOpen } from "../../components/kit";
import { Skeleton } from "../../components/ui/skeleton";
import { Markdown } from "../../components/Markdown";
import { Button } from "../../components/ui/button";
import type { ChatMessage, Citation } from "../../lib/api";
import { citedSources, type Suggestion } from "../../lib/ask";
import { answerText, shareText } from "../../lib/export";
import { langOf } from "../../lib/item";
import { timeAgo } from "../../lib/util";
import { cn } from "../../lib/utils";
import { StreamAnswer } from "./StreamAnswer";

const thumbOf = (c: Citation) => ({
  thumb_url: c.thumb_url, thumb_aspect: "portrait" as const, kind: c.kind || "web", creator_handle: c.creator_handle, url: null, source_title: c.title, title: c.title,
});

/* ------------------------------------------------------------------------------------------------
 * Sources strip: a pill per cited save — its hue tile, title and, under it, the same [n] chip the answer uses.
 * (The number sits beside the title, never on the tile: a tiny specimen tile can't spare the room.) Also used by
 * the Digest's "Drawn from".
 * ---------------------------------------------------------------------------------------------- */

export function Sources({ citations, onCite, className }: { citations: Citation[]; onCite: (c: Citation) => void; className?: string }) {
  if (!citations.length) return null;
  return (
    <div aria-label="Sources" role="group"
      className={cn("no-scrollbar -mx-(--gutter) mt-3.5 flex gap-2 overflow-x-auto px-(--gutter) pb-1 [scroll-padding-inline:var(--gutter)]", className)}>
      {citations.map((c, i) => (
        <button key={c.n} type="button" onClick={() => onCite(c)}
          style={{ animationDelay: `${i * 24}ms` }}
          className="group/src flex min-h-[60px] w-[216px] flex-none animate-rise items-center gap-2.5 rounded-xl bg-muted/70 py-1.5 pr-3 pl-1.5 text-left press hover:bg-muted">
          {/* the title is right beside it, so the tile shows only its source glyph */}
          <Thumb r={thumbOf(c)} className="h-12 w-9 rounded-[7px] [&_.glyph]:[grid-row:1/-1] [&_.glyph]:place-self-center [&_.spec]:hidden" />
          <span className="min-w-0 flex-1">
            <span lang={langOf(c.title)} className="line-clamp-2 text-[13px] leading-4 font-semibold text-foreground/85 [&:lang(hi)]:leading-[18px]">{c.title}</span>
            <span className="mt-1 flex items-center gap-1.5 text-[12px] leading-4 text-muted-foreground">
              <span className="sr-only">Source</span>
              <span className="grid h-4 min-w-4 flex-none place-items-center rounded-full bg-card px-1 text-[10.5px] font-bold text-foreground/80 tabular shadow-[inset_0_0_0_1px_var(--border)]">{c.n}</span>
              {c.creator_handle && <span className="truncate">{at(c.creator_handle, c.kind)}</span>}
            </span>
          </span>
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * One question + its answer.
 * ---------------------------------------------------------------------------------------------- */

export function Question({ text }: { text: string }) {
  return (
    <h2 lang={langOf(text)}
      className="animate-rise font-display text-[22px] leading-7 font-semibold tracking-[-0.022em] text-balance whitespace-pre-wrap text-foreground [&:lang(hi)]:font-sans [&:lang(hi)]:leading-[34px]">
      {text}
    </h2>
  );
}

export function Answer({ m, question, streaming, status, bounds, onCite, saved, onSave }: {
  m: ChatMessage; question?: string | null; streaming: boolean; status: string | null; bounds: number[]; onCite: (c: Citation) => void;
  saved: boolean; onSave: () => void;
}) {
  async function share() {
    try { if (await shareText(question || "An answer from my saves", answerText(question ?? null, m.content, m.citations)) === "copied") toast("Answer copied"); }
    catch (e) { toast(`Couldn't copy it — ${errorText(e)}`); }
  }
  return (
    <>
      {/* while it streams every candidate shows; once it's written, only the sources it cites */}
      <Sources citations={streaming ? m.citations : citedSources(m.content, m.citations)} onCite={onCite} />
      <div className="mt-4 max-w-[68ch]">
        {m.content
          ? streaming ? <StreamAnswer text={m.content} bounds={bounds} citations={m.citations} onCite={onCite} />
            : <Markdown text={m.content} citations={m.citations} onCite={onCite} />
          : streaming && <Thinking status={status} />}
      </div>
      {m.id && !streaming && (
        <div className="mt-4 flex items-center gap-1">
          <Button size="sm" variant={saved ? "ghost" : "secondary"} disabled={saved} onClick={onSave}
            className={cn(saved && "text-success disabled:opacity-100")}>
            {saved ? <BookmarkCheck /> : <Bookmark />}{saved ? "Saved to library" : "Save to library"}
          </Button>
          <Button size="sm" variant="ghost" onClick={share}><Share />Share</Button>
        </div>
      )}
    </>
  );
}

/** Before the first token: what it's doing, over the shape of the answer to come. */
function Thinking({ status }: { status: string | null }) {
  return (
    <div role="status" aria-live="polite">
      <div className="flex items-center gap-2.5 text-sm font-semibold text-muted-foreground">
        <i className="size-[7px] animate-blink rounded-full bg-primary" />
        {status || "Thinking…"}
      </div>
      <div className="mt-4 space-y-2.5" aria-hidden>
        <Skeleton className="h-3.5 w-[92%]" />
        <Skeleton className="h-3.5 w-[84%]" />
        <Skeleton className="h-3.5 w-[60%]" />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Empty state: a serif prompt and starter questions from this library.
 * ---------------------------------------------------------------------------------------------- */

const SUGG_ICON: Record<string, ReactNode> = {
  "Latest save": <Bookmark />, "For your content": <Lightbulb />, "This week": <CalendarDays />,
};

export function Welcome({ topicName, suggestions, onPick, disabled, recent }: {
  topicName?: string; suggestions: Suggestion[]; onPick: (q: string) => void; disabled: boolean;
  recent: { id: number; title: string; created_at: string }[];
}) {
  return (
    <div className="pt-8">
      <h2 className="max-w-[18ch] animate-rise font-serif text-[2rem] leading-[2.375rem] font-medium tracking-[-0.022em] text-balance">
        {topicName ? <>What do you want to know about <em className="italic">{topicName}</em>?</>
          : <>What do you want to <em className="italic">remember</em>?</>}
      </h2>
      <p className="mt-3 max-w-[44ch] animate-rise text-[15px] leading-[22px] text-muted-foreground [animation-delay:40ms]">
        Answers come only from what you've saved, and every claim points back to its source.
      </p>

      <SectionLabel className="mb-1">Try asking</SectionLabel>
      <div className="-mx-(--gutter)">
        {suggestions.map((s, i) => {
          const hue = s.hue ? `tc-${topicHue(s.hue)}` : undefined;
          return (
            <button key={s.q} type="button" disabled={disabled} onClick={() => onPick(s.q)}
              style={{ animationDelay: `${60 + i * 24}ms` }}
              className={cn("group/s relative flex w-full animate-rise items-center gap-3.5 px-(--gutter) py-3.5 text-left transition-colors active:bg-muted/70 hover:bg-muted/40 disabled:opacity-50",
                "[&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+50px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']", hue)}>
              <span aria-hidden className={cn("grid size-9 flex-none place-items-center rounded-[10px] [&_svg]:size-[18px]",
                hue ? "bg-(--tc)/16 text-(--tc-ink)" : "bg-muted text-muted-foreground")}>
                {hue ? <i className="size-2.5 rounded-[3px] bg-(--tc)" /> : SUGG_ICON[s.over] ?? <MessageCircle />}
              </span>
              <span className="min-w-0 flex-1">
                <span className={cn("block truncate text-[12px] leading-4 font-semibold", hue ? "text-(--tc-ink)" : "text-muted-foreground")}>{s.over}</span>
                <span lang={langOf(s.q)} className="mt-0.5 block font-serif text-[16.5px] leading-6 text-foreground [overflow-wrap:anywhere]">{s.q}</span>
              </span>
              <ArrowUpRight aria-hidden className="size-[18px] flex-none text-subtle-foreground transition-transform duration-200 ease-out-quint group-hover/s:translate-x-0.5 group-hover/s:-translate-y-0.5 group-hover/s:text-foreground" />
            </button>
          );
        })}
      </div>

      {recent.length > 0 && <>
        <SectionLabel className="mb-1">Pick up where you left off</SectionLabel>
        <div className="-mx-(--gutter)">
          {recent.slice(0, 3).map((c) => (
            <Link key={c.id} to={`/ask/${c.id}`}
              className="relative flex min-h-12 items-center gap-3 px-(--gutter) py-2.5 transition-colors active:bg-muted/70 hover:bg-muted/40 [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-(--gutter) [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']">
              <MessageCircle aria-hidden className="size-[18px] flex-none text-subtle-foreground" />
              <span lang={langOf(c.title)} className="min-w-0 flex-1 truncate text-[15px] font-medium">{c.title}</span>
              <span className="tabular flex-none text-meta text-subtle-foreground">{timeAgo(c.created_at)}</span>
            </Link>
          ))}
        </div>
      </>}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Composer: docked above the tab bar (lined up with the column, right of the desktop rail); on a phone it sits on the
 * keyboard while it's up (the tab bar steps aside then). Paper fades in behind it so the page scrolls away underneath,
 * and it reports its height as `--composer-h` so the page can leave that much room at the end.
 * ---------------------------------------------------------------------------------------------- */

export function Composer({ value, onChange, onSend, busy, placeholder, onFocusChange, ref }: {
  value: string; onChange: (v: string) => void; onSend: () => void; busy: boolean; placeholder: string;
  onFocusChange: (f: boolean) => void; ref?: Ref<HTMLTextAreaElement>;
}) {
  const kb = useKeyboardOpen();
  const wrap = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const root = document.documentElement;
    const set = () => root.style.setProperty("--composer-h", `${Math.round(el.getBoundingClientRect().height)}px`);
    set();
    // toasts ("Conversation deleted · Undo", "Saved") sit above the composer, never on it
    root.style.setProperty("--toast-bottom", "calc(var(--tabbar-h) + var(--composer-h) - 12px + env(safe-area-inset-bottom))");
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(set) : null;
    ro?.observe(el);
    return () => { ro?.disconnect(); root.style.removeProperty("--composer-h"); root.style.removeProperty("--toast-bottom"); };
  }, []);
  return (
    <div ref={wrap} className={cn("composer pointer-events-none fixed inset-x-stage z-20 px-(--gutter) pt-9",
      "bg-[linear-gradient(to_bottom,transparent,var(--background)_55%)]",
      kb ? "bottom-0 pb-[calc(8px+env(safe-area-inset-bottom))]"
        : "bottom-[calc(var(--tabbar-h)+env(safe-area-inset-bottom))] pb-2.5 md:pb-4 xl:pb-6")}>
      <form onSubmit={(e) => { e.preventDefault(); onSend(); }}
        className="pointer-events-auto mx-auto flex max-w-[calc(var(--content-w)-2*var(--gutter))] items-end gap-1.5 rounded-[26px] border border-border bg-card p-1 pl-4 shadow-card transition-[box-shadow,border-color] duration-200 focus-within:border-foreground/20 focus-within:shadow-float dark:border-white/8 dark:bg-popover dark:focus-within:border-white/15">
        <textarea ref={ref} rows={1} enterKeyHint="send" placeholder={placeholder} value={value} aria-label="Your question"
          lang={langOf(value)} onChange={(e) => onChange(e.target.value)}
          onFocus={() => onFocusChange(true)} onBlur={() => onFocusChange(false)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); } }}
          className="max-h-[132px] min-h-11 flex-1 resize-none bg-transparent py-[11px] text-base leading-[22px] outline-none placeholder:text-subtle-foreground" />
        <Button size="icon" type="submit" disabled={!value.trim() || busy} aria-label="Send"
          className="disabled:bg-muted disabled:text-subtle-foreground disabled:opacity-100 disabled:shadow-none">
          <ArrowUp className="size-5" strokeWidth={2.25} />
        </Button>
      </form>
      <p aria-hidden className="mt-2 hidden text-center text-2xs text-subtle-foreground [@media(hover:hover)_and_(pointer:fine)]:xl:block">
        <Kbd className="h-5 min-w-5 text-[11px]">Enter</Kbd> to ask · <Kbd className="h-5 min-w-5 text-[11px]">Shift</Kbd>+<Kbd className="h-5 min-w-5 text-[11px]">Enter</Kbd> for a new line
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------------
 * Sheets
 * ---------------------------------------------------------------------------------------------- */

type HistoryItem = { id: number; title: string; scope?: string | null; created_at: string };

export function HistorySheet({ items, loading, error, current, onOpen, onDelete, onClose, scopeLabel }: {
  items: HistoryItem[] | undefined; loading: boolean; error: unknown;
  current: number | null; onOpen: (id: number) => void; onDelete: (id: number) => void; onClose: () => void;
  /** with shared vaults: which library each conversation was asked in */
  scopeLabel?: (c: HistoryItem) => { label: string; vault: { id: number; kind: string } | null };
}) {
  return (
    <Sheet onClose={onClose} label="Past conversations">
      <SheetHeading>Past conversations</SheetHeading>
      {!items && loading && <div className="space-y-3 py-2"><Skeleton className="h-5 w-4/5" /><Skeleton className="h-5 w-3/5" /></div>}
      {!items && !loading && <p className="py-3 text-muted-foreground">{errorText(error) ?? "Couldn't load your conversations."}</p>}
      {items && items.length === 0 && <p className="py-3 text-muted-foreground">Nothing yet. Your questions and answers will wait for you here.</p>}
      {items?.map((c) => {
        const here = c.id === current;
        return (
          <div key={c.id} className="flex items-center border-border [&+&]:border-t">
            <button type="button" onClick={() => onOpen(c.id)} aria-current={here ? "page" : undefined}
              className="flex min-h-[56px] min-w-0 flex-1 flex-col justify-center py-2 pr-2 text-left active:opacity-60">
              <span lang={langOf(c.title)} className="truncate text-[15.5px] font-semibold">{c.title}</span>
              <span className="flex items-center gap-1.5 text-meta text-muted-foreground">
                {here && <><span className="font-semibold text-foreground">Open now</span><span aria-hidden>·</span></>}
                {scopeLabel && (() => { const sc = scopeLabel(c); return <>
                  <span className="inline-flex min-w-0 items-center gap-1.5 truncate">{sc.vault && <VaultDot vault={sc.vault} className="size-2" />}<span className="sr-only">Asked in </span>{sc.label}</span>
                  <span aria-hidden>·</span></>; })()}
                <span className="tabular">{timeAgo(c.created_at)}</span>
              </span>
            </button>
            <IconButton label={`Delete “${c.title}”`} onClick={() => onDelete(c.id)} className="-mr-2 text-muted-foreground [&_svg]:size-[18px]"><Trash2 /></IconButton>
          </div>
        );
      })}
    </Sheet>
  );
}
