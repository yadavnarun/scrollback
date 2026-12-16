/**
 * Scrollback kit: the shared building blocks every page uses. Read frontend/DESIGN.md before adding to it.
 * Built on Tailwind v4 tokens (src/app.css) + shadcn/ui (src/components/ui) + TanStack Query (src/lib/query.ts).
 */
import React, { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode, type SetStateAction } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useInfiniteQuery, useIsRestoring, useQuery, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { cva, type VariantProps } from "class-variance-authority";
import { Check, ChevronLeft, ChevronRight, Compass, Copy, House, Plus, RotateCcw, SearchX, WifiOff } from "lucide-react";
import { toast } from "sonner";
import { api, type Citation, type ListQuery, type Page, type ReelCard as Card, type TopicRef } from "../lib/api";
import { langOf } from "../lib/item";
import { hostLabel, serverName } from "../lib/deployment";
import { errorText, isNetworkError, isNotFound, isOffline, useApi } from "../lib/query";
import { runInScope, scopedKey, useScope } from "../lib/scope";
import { kindLabel } from "../lib/share";
import { timeAgo } from "../lib/util";
import { cn } from "../lib/utils";
import { allocatedHue, buzz, canGoBack, errorAction, ERROR_TITLE, mergeFirstPage, topicHueStore, type AllocHue } from "../lib/ux";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogTitle } from "./ui/dialog";
import { Drawer, DrawerContent, DrawerTitle } from "./ui/drawer";
import { Skeleton } from "./ui/skeleton";
import { Icon } from "./icons";

export { Icon };
import { Logo } from "./Logo";
export { Logo, Mark, Wordmark } from "./Logo";
export { useApi, errorText, isNetworkError, isNotFound } from "../lib/query";
export { canGoBack } from "../lib/ux";
export { confirmDialog, promptDialog } from "./confirm";
export { toast };

/* ============================================================================================
 * Text helpers
 * ========================================================================================== */

/** "@handle" for social accounts; subreddits and sites (r/startups, news.ycombinator.com) read as-is. */
export function at(handle: string, kind?: string | null): string {
  return kind && ["instagram", "youtube", "tiktok", "x"].includes(kind) && !handle.startsWith("r/") ? `@${handle}` : handle;
}

/** A meta line split by "·" that never leaves a separator dangling at the start or end of a wrapped line. */
export function Dots({ className = "", children }: { className?: string; children: ReactNode }) {
  const items = React.Children.toArray(children).filter(Boolean);
  return (
    <div className={cn("dots block min-w-0 overflow-hidden text-meta font-medium text-muted-foreground", className)}>
      <div className="-ml-3.5 flex flex-wrap items-center gap-y-0.5">
        {items.map((c, i) => (
          <span key={i} className="di inline-flex min-w-0 max-w-full items-center whitespace-nowrap before:w-3.5 before:flex-none before:text-center before:text-subtle-foreground before:content-['·']">{c}</span>
        ))}
      </div>
    </div>
  );
}

/* ============================================================================================
 * Topic hues
 * ========================================================================================== */

/** Every hue token (`--t-<hue>`, `.tc-<hue>`). Coral is the brand and is never given to a topic. */
export const TOPIC_HUES = ["coral", "tangerine", "lime", "mint", "cyan", "sky", "iris", "orchid", "rose", "clay", "slate"] as const;
export type TopicHue = (typeof TOPIC_HUES)[number];
/**
 * A topic's hue. Put `tc-${topicHue(name)}` on an element, then use `bg-(--tc)/15`, `text-(--tc-ink)`, `bg-(--tc)`.
 * Hues are allocated across the user's topics (App registers the topic list), so up to 9 topics never share one,
 * and a topic keeps its hue on this device.
 */
export const topicHue = (name: string): TopicHue => allocatedHue(name) as AllocHue & TopicHue;
/** Re-render when topic hues are (re)allocated. App uses it so every screen picks up the final colours. */
export const useTopicHueVersion = () => useSyncExternalStore(topicHueStore.subscribe, topicHueStore.version, topicHueStore.version);

/** Topic name with its hue dot. Tappable → the topic's list. Quiet enough for meta lines. */
export function TopicTag({ t, link = true }: { t: TopicRef; link?: boolean }) {
  const cls = cn("topic-tag inline-flex min-w-0 items-center gap-1.5 font-semibold text-(--tc-ink)", `tc-${topicHue(t.name)}`);
  const inner = <><i aria-hidden className="dot size-[7px] flex-none rounded-[2px] bg-(--tc)" /><span className="truncate">{t.name}</span></>;
  return link ? (
    <Link to={`/topics/${t.id}`} className={cn(cls, "relative -my-[3px] py-[3px] after:absolute after:-inset-y-2 after:-inset-x-1 after:content-[''] active:opacity-60")}
      onClick={(e) => e.stopPropagation()}>{inner}</Link>
  ) : <span className={cls}>{inner}</span>;
}

/* ============================================================================================
 * Chips
 * ========================================================================================== */

export const chipVariants = cva(
  "relative inline-flex h-9 flex-none items-center gap-1.5 whitespace-nowrap rounded-full px-3.5 text-sm font-semibold press " +
    "after:absolute after:-inset-y-1.5 after:inset-x-0 after:content-[''] [&_svg]:size-4 [&_svg]:shrink-0 disabled:opacity-45",
  {
    variants: {
      tone: {
        /** filter / toggle chip: muted → ink when selected */
        default: "bg-muted text-muted-foreground hover:text-foreground aria-pressed:bg-foreground aria-pressed:text-background data-[on=true]:bg-foreground data-[on=true]:text-background",
        /** an AI suggestion the user hasn't accepted yet */
        suggested: "bg-transparent text-foreground shadow-none outline-[1.5px] outline-dashed -outline-offset-[1.5px] outline-foreground/35",
        /** add / create */
        ghost: "bg-transparent text-muted-foreground shadow-[inset_0_0_0_1px_var(--border)] hover:text-foreground",
        /** topic hue chip — pair with tc-<hue> */
        topic: "bg-(--tc)/16 text-(--tc-ink) aria-pressed:bg-(--tc) aria-pressed:text-background",
      },
      size: { default: "", sm: "h-8 px-3 text-[13.5px]" },
    },
    defaultVariants: { tone: "default", size: "default" },
  },
);

/** Filter / toggle chip. Pass `pressed` for toggles (sets aria-pressed). Lay several out in <ChipRow>. */
export function Chip({ className, tone, size, pressed, ...props }: React.ComponentProps<"button"> & VariantProps<typeof chipVariants> & { pressed?: boolean }) {
  return <button type="button" aria-pressed={pressed} className={cn(chipVariants({ tone, size }), className)} {...props} />;
}

/** One-line horizontally scrolling chip row that bleeds to the screen edges. */
export function ChipRow({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn("no-scrollbar -mx-(--gutter) flex gap-2 overflow-x-auto px-(--gutter) py-1", className)}>{children}</div>;
}

/** Tappable tag → every item with that tag. Entities (people, products) → a search. */
export function TagChips({ tags, entities = [] }: { tags: string[]; entities?: string[] }) {
  if (!tags.length && !entities.length) return null;
  // 32px chips with a 44px hit area (invisible ::after)
  const base = "relative inline-flex h-8 items-center rounded-full px-3 text-[13.5px] font-semibold press after:absolute after:inset-x-0 after:-inset-y-1.5 after:content-['']";
  return (
    <div className="flex flex-wrap gap-x-1.5 gap-y-2.5">
      {tags.map((t) => (
        <Link key={t} className={cn(base, "bg-muted text-muted-foreground hover:text-foreground active:bg-secondary")} to={`/list?tag=${encodeURIComponent(t)}`}>
          <span aria-hidden className="mr-px font-medium text-subtle-foreground">#</span>{t}
        </Link>
      ))}
      {entities.map((e) => (
        <Link key={e} className={cn(base, "text-foreground/80 shadow-[inset_0_0_0_1px_var(--border)] hover:bg-muted")} to={`/search?q=${encodeURIComponent(e)}`}>{e}</Link>
      ))}
    </div>
  );
}

/* ============================================================================================
 * Thumbnails
 * ========================================================================================== */

type ThumbSrc = Pick<Card, "thumb_url" | "thumb_aspect" | "kind" | "creator_handle" | "url" | "source_title"> & { title?: string | null; file_type?: string | null };

/** Text for a specimen tile: first words of the title, file extensions and placeholder titles dropped. */
export function specimenText(t: string): string {
  const s = t.replace(/^New save — processing…$/, "").replace(/\.(png|jpe?g|webp|gif|heic|mp4|mov|webm|pdf|docx?|pptx|xlsx|epub|odt|odp|ods|rtf|txt|md|csv|json|mp3|m4a|wav|ogg|opus|flac|aac)\b/gi, "").replace(/[_]+/g, " ").trim();
  return s.split(/\s+/).slice(0, 8).join(" ");
}

/** The 60×80 thumbnail slot. With no picture it becomes a "specimen tile": the title typeset on paper tinted by
 *  the source's hue, with a hue tab on top. Resize with utilities (`className="w-[42px] h-14"`).
 *  Documents and audio carry their file type ("PDF", "MP3") — in the tile's foot instead of the glyph, or as a slip
 *  in the corner of a picture (a PDF's first page, an episode's cover). */
export function Thumb({ r, className = "" }: { r: ThumbSrc; className?: string }) {
  const ftype = r.file_type?.trim() || null;
  if (!r.thumb_url) {
    const words = specimenText(r.title || r.source_title || kindLabel(r.kind));
    return (
      <div className={cn("thumb tile", `k-${r.kind}`, className)} aria-hidden="true">
        <span className="spec">{words}</span>
        {ftype ? <b className="glyph ftype">{ftype}</b> : <i className="glyph"><Icon name={r.kind} /></i>}
      </div>
    );
  }
  return (
    <div className={cn("thumb", r.thumb_aspect || "portrait", className)}>
      <img src={r.thumb_url} alt="" loading="lazy" decoding="async"
        onLoad={(e) => e.currentTarget.classList.add("ok")} onError={(e) => e.currentTarget.classList.add("ok")}
        ref={(el) => { if (el?.complete) el.classList.add("ok"); }} />
      <i className="glyph"><Icon name={r.kind} /></i>
      {ftype && <b className="ftype" aria-hidden>{ftype}</b>}
    </div>
  );
}

/* ============================================================================================
 * Item rows
 * ========================================================================================== */

/** Pipeline steps in order (StatusLine dots, the item page's processing panel). */
// The backend's run order (app.pipeline.registry): notes are written right after transcribe + visual (which run side by
// side), then checked, the edit analysed and everything filed.
export const STEPS = ["fetch", "media", "transcribe", "visual", "understand", "verify", "craft", "index"] as const;
export const STEP_LABEL: Record<string, string> = {
  fetch: "Fetching", media: "Preparing", visual: "Reading the screen", transcribe: "Transcribing", craft: "Studying the edit", understand: "Understanding", verify: "Double-checking", index: "Filing",
};

/** Processing progress (8 step dots) or a failure with its one fix. Renders nothing for ready items. */
export function StatusLine({ r, onChanged }: { r: Card; onChanged?: () => void }) {
  const nav = useNavigate();
  if (r.status === "ready") return null;
  if (r.status === "failed") {
    const act = errorAction(r.error_code);
    return (
      <div className="status-line mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-meta font-semibold text-destructive">
        <span>{ERROR_TITLE[r.error_code || ""] || "Couldn't process this"}</span>
        {act && <Button size="xs" variant="secondary" className="text-foreground" onClick={async (e) => {
          e.preventDefault(); e.stopPropagation();
          if (act.to) nav(act.to);
          else if (act.action === "retry") { await api.retry(r.id); onChanged?.(); }
          else if (act.action === "delete") { await api.deleteReel(r.id); onChanged?.(); }
        }}>{act.label}</Button>}
      </div>
    );
  }
  const idx = r.status === "queued" ? -1 : STEPS.indexOf((r.current_step || "fetch") as (typeof STEPS)[number]);
  // The coral dots carry the progress; the label stays quiet so a list of processing rows isn't a wall of coral.
  return (
    <div className="status-line mt-2 flex items-center gap-2 text-meta font-semibold text-muted-foreground">
      <span className="inline-flex gap-[3px]" aria-hidden>
        {STEPS.map((s, i) => (
          <i key={s} className={cn("size-1.5 rounded-full bg-border", i < idx && "bg-primary", i === idx && "animate-blink bg-primary")} />
        ))}
      </span>
      <span>{r.status === "queued" ? "Waiting" : STEP_LABEL[r.current_step || ""] || "Processing"}…</span>
    </div>
  );
}

const MATCH_LABEL: Record<string, string> = {
  insight: "key points", summary: "summary", note: "your note", screen: "on-screen text", caption: "caption",
  transcript: "transcript", body: "text", craft: "how it's made",
};

/** rows are full-bleed inside the page gutter; put them in <List> (or any `-mx-(--gutter)` wrapper) */
const ROW = "item-row group/row relative flex min-h-20 gap-3.5 px-(--gutter) py-3.5 transition-colors duration-150 active:bg-muted/70 hover:bg-muted/40 " +
  "[content-visibility:auto] [contain-intrinsic-size:auto_108px] " +
  "[&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-[calc(var(--gutter)+74px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

/** Marks an item from the sample library, wherever items are listed. */
export function SampleTag({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex h-[18px] flex-none items-center rounded-full bg-foreground/8 px-1.5 text-[11px] font-semibold tracking-wide text-foreground/70 uppercase", className)}
      title="From the sample library. Remove it in Settings.">Sample</span>
  );
}

/** The canonical list row: thumb · title · one line of context · meta (topic, creator, age). */
export function ItemRow({ r, onChanged, showSnippet = false }: { r: Card; onChanged?: () => void; showSnippet?: boolean }) {
  const title = r.title || r.source_title || (r.status === "failed" ? "Couldn't process this save" : `New save from ${hostOf(r.url) || kindLabel(r.kind)}`);
  return (
    <Link to={`/reels/${r.id}`} state={{ card: r }} viewTransition className={ROW}>
      <Thumb r={{ ...r, title }} />
      <div className="min-w-0 flex-1">
        <div className="line-clamp-2 font-display text-[17px] leading-[22px] font-semibold tracking-[-0.014em] text-foreground [&:lang(hi)]:font-sans [&:lang(hi)]:leading-[26px]">{title}</div>
        {r.link_reason ? <div className="mt-1 line-clamp-2 text-sm text-foreground/75"><span aria-hidden className="text-subtle-foreground">↔</span> {r.link_reason}</div>
          : showSnippet && r.snippet ? <div className="mt-1 line-clamp-2 text-sm text-foreground/75 [&_mark]:rounded-[3px] [&_mark]:bg-marker-soft [&_mark]:px-px [&_mark]:text-inherit">{r.snippet}</div>
          : r.summary && <div className="mt-1 line-clamp-2 text-sm leading-[19px] text-muted-foreground">{r.summary}</div>}
        <StatusLine r={r} onChanged={onChanged} />
        {r.status === "ready" && (
          <Dots className="mt-2">
            {r.sample && <SampleTag />}
            {r.topics[0] && <>{<TopicTag t={r.topics[0]} />}{r.topics.length > 1 && <span className="ml-1 text-subtle-foreground">+{r.topics.length - 1}</span>}</>}
            {r.creator_handle && <span className="truncate">{at(r.creator_handle, r.kind)}</span>}
            <span className="tabular">{timeAgo(r.created_at)}</span>
            {r.partial && <span title="Video unavailable — saved from caption and cover">partial</span>}
            {showSnippet && r.match && <span>in {MATCH_LABEL[r.match] || r.match}</span>}
          </Dots>
        )}
      </div>
    </Link>
  );
}

const hostOf = (u: string | null | undefined) => { try { return u ? new URL(u).hostname.replace(/^www\./, "") : ""; } catch { return ""; } };

/** Full-bleed container for rows (cancels the page gutter). */
export function List({ className, children, ...rest }: React.ComponentProps<"div">) {
  return <div className={cn("-mx-(--gutter)", className)} {...rest}>{children}</div>;
}

export function SkeletonRows({ n = 4 }: { n?: number }) {
  return (
    <List aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="flex gap-3.5 px-(--gutter) py-3.5" style={{ opacity: 1 - i * 0.16 }}>
          <Skeleton className="h-20 w-[60px] rounded-[10px]" />
          <div className="flex-1 pt-0.5">
            <Skeleton className="h-[17px] w-4/5" />
            <Skeleton className="mt-2.5 h-3.5 w-[95%]" />
            <Skeleton className="mt-3 h-3 w-2/5" />
          </div>
        </div>
      ))}
    </List>
  );
}

/* ============================================================================================
 * Page structure
 * ========================================================================================== */

/** Sticky top bar for sub-pages. `back` adds the back button; string titles are set for you; children go right. */
export function TopBar({ title, back = false, children }: { title?: ReactNode; back?: boolean; children?: ReactNode }) {
  const goBack = useBack();
  return (
    <div data-slot="topbar" className="sticky top-0 z-10 -mx-(--gutter) flex min-h-14 items-center gap-1 bg-background/88 px-[calc(var(--gutter)-8px)] pt-[env(safe-area-inset-top)] backdrop-blur-xl backdrop-saturate-150 [&_.iconbtn]:text-foreground/80">
      {back && <IconButton label="Back" className="text-foreground" onClick={goBack}><ChevronLeft className="size-6" strokeWidth={2} /></IconButton>}
      {title !== undefined && (typeof title === "string"
        ? <h1 className={cn("min-w-0 truncate font-display font-semibold", back ? "text-heading" : "pl-2 text-title")}>{title}</h1>
        : title)}
      <span className="flex-1" />
      {children}
    </div>
  );
}

/** A top-level page's masthead: eyebrow (date / context), a big display title, actions on the right. */
export function PageHeader({ eyebrow, title, children, className }: { eyebrow?: ReactNode; title: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <header className={cn("flex items-end gap-2 pt-[calc(env(safe-area-inset-top)+20px)] pb-3", className)}>
      <div className="min-w-0 flex-1">
        {eyebrow && <div className="eyebrow tabular mb-1">{eyebrow}</div>}
        <h1 className="font-display text-display font-bold text-foreground">{title}</h1>
      </div>
      {children && <div className="-mr-2.5 mb-0.5 flex items-center">{children}</div>}
    </header>
  );
}

/** Section heading inside a page: sentence case, display face, optional count and a quiet "see all" on the right. */
export function SectionLabel({ children, count, more, className }: { children: ReactNode; count?: number; more?: { to: string; label?: string }; className?: string }) {
  return (
    <div className={cn("mt-9 mb-2.5 flex items-baseline gap-2", className)}>
      <h2 className="font-display text-base leading-[22px] font-semibold tracking-[-0.012em] text-foreground">{children}</h2>
      {count !== undefined && <span className="tabular text-meta font-semibold text-subtle-foreground">{count}</span>}
      {more && <Link to={more.to} className="ml-auto inline-flex items-center gap-0.5 py-2 -my-2 text-meta font-semibold text-muted-foreground hover:text-foreground">
        {more.label ?? "See all"}<ChevronRight className="size-3.5" />
      </Link>}
    </div>
  );
}

/** 44px round icon button. `label` is required (it is the aria-label). `ref` passes through (Radix `asChild` triggers). */
export function IconButton({ label, className, children, ...rest }: Omit<React.ComponentProps<typeof Button>, "aria-label"> & { label: string }) {
  return <Button variant="ghost" size="icon" aria-label={label} className={cn("iconbtn text-muted-foreground", className)} {...rest}>{children}</Button>;
}

/**
 * The floating "save something" button (phone/tablet; the desktop rail has its own). Hides while scrolling down
 * (`hidden`). One coral thing per screen: while another coral CTA (a default <Button>, or `[data-primary-cta]`) is
 * in view, the FAB turns ink instead of competing with it.
 */
export function Fab({ hidden, label = "Save a link or image", className, ...rest }: React.ComponentProps<"button"> & { hidden?: boolean; label?: string }) {
  const quiet = useCoralInView();
  return <button type="button" className={cn("fab", quiet && "quiet", hidden && "hide", className)} aria-label={label} {...rest}><Plus /></button>;
}

/** True while a coral primary action inside <main> is on screen. */
function useCoralInView(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const root = document.querySelector("main");
    if (!root || typeof IntersectionObserver === "undefined") return;
    const seen = new Set<Element>();
    const visible = new Set<Element>();
    const io = new IntersectionObserver((es) => {
      for (const e of es) (e.isIntersecting ? visible.add(e.target) : visible.delete(e.target));
      setOn(visible.size > 0);
    });
    const scan = () => {
      for (const el of [...visible]) if (!el.isConnected) visible.delete(el);
      for (const el of [...seen]) if (!el.isConnected) { io.unobserve(el); seen.delete(el); }
      root.querySelectorAll(".cta-primary, [data-primary-cta]").forEach((el) => { if (!seen.has(el)) { seen.add(el); io.observe(el); } });
      setOn(visible.size > 0);
    };
    let t = 0;
    const mo = new MutationObserver(() => { cancelAnimationFrame(t); t = requestAnimationFrame(scan); });
    mo.observe(root, { childList: true, subtree: true });
    scan();
    return () => { mo.disconnect(); io.disconnect(); cancelAnimationFrame(t); };
  }, []);
  return on;
}

/**
 * A page's own sticky bottom action bar (Recall's grade buttons, Share's View/Done, Welcome's Continue). It reports
 * its height as `--bottom-bar-h` so toasts sit above it instead of covering the buttons.
 */
export function BottomBar({ className, ref: fwd, ...rest }: React.ComponentProps<"div">) {
  const ref = useBottomBar<HTMLDivElement>();
  return <div ref={(el) => { ref.current = el; if (typeof fwd === "function") fwd(el); else if (fwd) fwd.current = el; }}
    data-bottom-bar="measured" className={cn("sticky bottom-0 z-10", className)} {...rest} />;
}

/** Measure an element as the page's bottom bar (sets `--bottom-bar-h` on <html> while mounted). */
export function useBottomBar<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const root = document.documentElement;
    const set = () => root.style.setProperty("--bottom-bar-h", `${Math.round(el.getBoundingClientRect().height)}px`);
    set();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(set) : null;
    ro?.observe(el);
    return () => { ro?.disconnect(); root.style.removeProperty("--bottom-bar-h"); };
  }, []);
  return ref;
}

/** In-app Back: the previous screen when there is one in this app, otherwise Today (never off to another site). */
export function useBack(fallback = "/") {
  const nav = useNavigate();
  return useCallback(() => { if (canGoBack()) nav(-1); else nav(fallback, { replace: true }); }, [nav, fallback]);
}

/** Subscribe to a CSS media query. */
export function useMediaQuery(query: string): boolean {
  const get = () => typeof matchMedia === "function" && matchMedia(query).matches;
  const [on, setOn] = useState(get);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const m = matchMedia(query);
    const ch = () => setOn(m.matches);
    ch();
    m.addEventListener("change", ch);
    return () => m.removeEventListener("change", ch);
  }, [query]);
  return on;
}
/** ≥1280px: the desktop rail layout. */
export const DESKTOP = "(min-width: 1280px)";
export const useDesktop = () => useMediaQuery(DESKTOP);

/** True while a phone's on-screen keyboard is up (`<html data-kb>`, maintained by the shell). */
export function useKeyboardOpen(): boolean {
  return useSyncExternalStore(
    (f) => { const mo = new MutationObserver(f); mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-kb"] }); return () => mo.disconnect(); },
    () => document.documentElement.hasAttribute("data-kb"), () => false);
}

/** Keyboard key / UI label set like a key cap. `hint` = only shown on keyboard-and-pointer devices. */
export function Kbd({ children, className, hint = false }: { children: ReactNode; className?: string; hint?: boolean }) {
  return (
    <kbd aria-hidden={hint || undefined} className={cn(
      "mx-0.5 inline-flex h-6 min-w-6 items-center justify-center rounded-md border border-border border-b-2 bg-card px-1.5 font-sans text-[13px] font-semibold text-foreground",
      hint && "hidden [@media(hover:hover)_and_(pointer:fine)]:inline-flex", className)}>{children}</kbd>
  );
}

/** A value the user needs to type somewhere else (server URL, endpoint) with a copy button. */
export function CopyField({ label, value }: { label: string; value: string }) {
  const [done, setDone] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(value); setDone(true); setTimeout(() => setDone(false), 1600); }
    catch { toast("Couldn't copy — select the text instead"); }
  }
  return (
    <div className="flex min-h-12 items-center gap-2 rounded-xl bg-muted pl-3.5">
      <div className="min-w-0 flex-1 py-1.5">
        <div className="text-2xs font-semibold uppercase tracking-[0.08em] text-subtle-foreground">{label}</div>
        <div className="truncate font-mono text-[13px] text-foreground select-all">{value}</div>
      </div>
      <button type="button" onClick={copy} aria-label={`Copy ${label}`}
        className="grid size-11 flex-none place-items-center rounded-xl text-muted-foreground press hover:text-foreground">
        {done ? <Check className="size-[18px] text-success" strokeWidth={2.25} /> : <Copy className="size-[18px]" />}
      </button>
    </div>
  );
}

/** A quiet aside: an honest caveat or a tip. Tinted fill, no side stripe. */
export function Aside({ icon, children, className }: { icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn("flex gap-3 rounded-2xl bg-muted/70 p-4 text-[14px] leading-[21px] text-muted-foreground [&_b]:font-semibold [&_b]:text-foreground", className)}>
      {icon && <span className="mt-px flex-none text-foreground/70 [&_svg]:size-[18px]">{icon}</span>}
      <div className="min-w-0 text-pretty">{children}</div>
    </div>
  );
}

/** Source / platform glyph on a small tile tinted by the source's hue (`k-<kind>` → `--kh`). */
export function Glyph({ kind, round = false, className }: { kind: string; round?: boolean; className?: string }) {
  return (
    <span aria-hidden className={cn(
      `k-${kind}`, "grid size-10 flex-none place-items-center bg-(--kh)/14 text-[color-mix(in_oklab,var(--kh)_68%,var(--foreground))] [&_svg]:size-[19px]",
      round ? "rounded-full" : "rounded-[12px]", className)}>
      <Icon name={kind} />
    </span>
  );
}

/* ============================================================================================
 * States
 * ========================================================================================== */

/** Empty / error state: a short, warm headline and one line of help (+ an optional action as children). */
export function Empty({ title, children, icon, className, heading }: { title: string; children?: ReactNode; icon?: ReactNode; className?: string; heading?: boolean }) {
  const Title = heading ? "h1" : "div";
  return (
    <div className={cn("empty mx-auto flex max-w-[34ch] flex-col items-center px-3 py-14 text-center text-[15px] text-muted-foreground [&_p]:m-0 [&_.btn]:mt-4", className)}>
      {icon && <div className="mb-4 grid size-12 place-items-center rounded-2xl bg-muted text-muted-foreground [&_svg]:size-6">{icon}</div>}
      <Title className="mb-1.5 font-display text-heading font-semibold text-foreground text-balance">{title}</Title>
      {children}
    </div>
  );
}

/**
 * In-page "not found" for a missing save / topic / creator / conversation: human copy and a way out, no retry
 * (a deleted thing won't come back). Use the full-page <NotFoundPage> for unknown routes.
 */
export function NotFound({ title = "Nothing lives here", children, className }: { title?: string; children?: ReactNode; className?: string }) {
  return (
    <Empty title={title} icon={<SearchX />} className={className} heading>
      <p>{children ?? "It may have been deleted or merged into something else."}</p>
      <div className="mt-5 flex flex-wrap justify-center gap-2">
        <Button variant="secondary" asChild><Link to="/"><House />Today</Link></Button>
        <Button variant="ghost" asChild><Link to="/browse"><Compass />Browse</Link></Button>
      </div>
    </Empty>
  );
}

/**
 * The one error state: friendly copy for offline / Mac unreachable / not found / server trouble, never raw transport
 * text ("Failed to fetch"). `notFound` replaces the 404 branch (e.g. "This save was deleted"). Retry only when it can help.
 */
export function ErrorState({ error, onRetry, title, notFound, className }: {
  error: unknown; onRetry?: () => void; title?: string; notFound?: { title: string; body?: ReactNode }; className?: string;
}) {
  if (isNotFound(error)) return <NotFound title={notFound?.title} className={className}>{notFound?.body}</NotFound>;
  const net = isNetworkError(error);
  const head = title ?? (net ? (isOffline() ? "You're offline" : `Can't reach ${serverName()}`) : "Something went wrong");
  return (
    <Empty title={head} icon={net ? <WifiOff /> : <RotateCcw />} className={className}>
      <p>{errorText(error)}</p>
      {onRetry && <Button variant="secondary" className="mt-4" onClick={onRetry}>Try again</Button>}
    </Empty>
  );
}

/** Full-page 404 for unknown routes (inside the tab shell). */
export function NotFoundPage() {
  return (
    <div className="flex min-h-[70dvh] flex-col items-center justify-center pt-[env(safe-area-inset-top)] text-center">
      <Logo size="lg" />
      <h1 className="mt-8 font-display text-title font-semibold text-balance">Nothing lives here</h1>
      <p className="mt-2 max-w-[34ch] text-[15px] text-muted-foreground text-pretty">That link doesn't lead to anything in your library. It may be mistyped, or from an older version.</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <Button variant="secondary" asChild><Link to="/" replace><House />Today</Link></Button>
        <Button variant="ghost" asChild><Link to="/browse" replace><Compass />Browse</Link></Button>
      </div>
    </div>
  );
}

/** A one-line, non-blocking offline note for screens that still have (cached) data to show. */
export function OfflineNote({ error, className }: { error: unknown; className?: string }) {
  if (!error || !isNetworkError(error)) return null;
  return (
    <div role="status" className={cn("inline-flex w-fit max-w-full items-center gap-2 rounded-full bg-muted py-1.5 pr-3.5 pl-3 text-meta font-semibold text-foreground/80", className)}>
      <WifiOff className="size-3.5 flex-none" />
      <span className="min-w-0">{isOffline() ? "Offline — showing what's on this device" : `Can't reach ${serverName()} — showing what's on this device`}</span>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <div className={cn("spinner size-5 animate-spin rounded-full border-2 border-border border-t-primary", className)} role="status" aria-label="Loading" />;
}

/**
 * Compatibility wrapper over sonner: shows `msg` whenever it changes, calls `onDone` when it goes away.
 * New code: `import { toast } from "sonner"` (or from kit) and call `toast("Saved")` directly.
 */
export function Toast({ msg, onDone, action }: { msg: string | null; onDone: () => void; action?: { label: string; run: () => void } }) {
  const id = useId();
  const done = useRef(onDone);
  done.current = onDone;
  useEffect(() => {
    if (!msg) return;
    toast(msg, {
      id, duration: action ? 4000 : 2600,
      action: action ? { label: action.label, onClick: () => action.run() } : undefined,
      onAutoClose: () => done.current(), onDismiss: () => done.current(),
    });
  }, [msg, action, id]);
  useEffect(() => () => { toast.dismiss(id); }, [id]);
  return null;
}

/* ============================================================================================
 * Sheets (bottom drawer)
 * ========================================================================================== */

/**
 * Bottom sheet (vaul drawer). Mount it to open; it calls `onClose` after it has animated away
 * (drag down, tap outside, Esc, or the phone's back gesture). Unmounting it closes it instantly.
 *
 * - Focus moves into the sheet and is trapped there; on close it returns to whatever opened it.
 * - It adds one history entry so the phone's Back gesture closes it; closing consumes that entry, and navigating
 *   from inside the sheet replaces it (see main.tsx), so the page never needs two Backs.
 * - `desktop="dialog"`: on ≥1280px render as a centred dialog instead (forms like "Save something").
 */
export function Sheet({ onClose, children, label, className, desktop = "sheet" }: {
  onClose: () => void; children: ReactNode; label?: string; className?: string; desktop?: "sheet" | "dialog";
}) {
  // Mount closed, open on the next frame: Radix only focuses/traps when `open` flips to true (vaul 1.1).
  const [open, setOpen] = useState(false);
  const close = useRef(onClose);
  close.current = onClose;
  const finished = useRef(false);
  const trigger = useRef<HTMLElement | null>(null);
  const isDesktop = useMediaQuery(DESKTOP);
  const asDialog = desktop === "dialog" && isDesktop;
  const finish = useCallback(() => { if (!finished.current) { finished.current = true; close.current(); } }, []);
  const dismiss = useCallback(() => {
    setOpen(false);
    setTimeout(finish, 450); // in case the drawer never reports the end of its exit animation
  }, [finish]);

  useEffect(() => {
    trigger.current = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
    const raf = requestAnimationFrame(() => setOpen(true));
    return () => {
      cancelAnimationFrame(raf);
      // Give focus back to the trigger (Radix can't when the parent unmounts us), unless something else took it.
      const t = trigger.current;
      setTimeout(() => {
        const a = document.activeElement;
        if (t?.isConnected && (!a || a === document.body)) t.focus({ preventScroll: true });
      }, 0);
    };
  }, []);

  useEffect(() => {
    // The phone's back gesture should close the sheet, not leave the page. The push is deferred a tick so
    // StrictMode's mount→unmount→mount replay (dev) doesn't push/back twice and land on the wrong entry.
    let pushed = false;
    const t = setTimeout(() => { history.pushState({ ...(history.state || {}), sheet: true }, ""); pushed = true; }, 0);
    const pop = () => { if (!history.state?.sheet) dismiss(); };
    addEventListener("popstate", pop);
    buzz(6);
    return () => {
      clearTimeout(t);
      removeEventListener("popstate", pop);
      // Still on our entry (closed by drag/Esc/tap outside): consume it. If a navigation replaced it, nothing to do.
      if (pushed && history.state?.sheet) history.back();
    };
  }, [dismiss]);

  const body = <div className={cn("sheet-body overflow-y-auto overscroll-contain px-(--gutter) pt-2 pb-[calc(20px+env(safe-area-inset-bottom))]", asDialog && "px-6 pt-6 pb-6", className)}>{children}</div>;
  if (asDialog) {
    return (
      <Dialog open={open} onOpenChange={(o) => { if (!o) dismiss(); }}>
        <DialogContent aria-describedby={undefined} showCloseButton={false} overlayClassName="backdrop"
          onAnimationEnd={() => { if (!open) finish(); }}
          className="max-h-[min(720px,88dvh)] w-[min(560px,calc(100vw-2*var(--gutter)))] max-w-none gap-0 overflow-hidden rounded-[28px] border-0 bg-popover p-0 shadow-float sm:max-w-none xl:left-(--stage-center) dark:border dark:border-white/6">
          <DialogTitle className="sr-only">{label ?? "Options"}</DialogTitle>
          {body}
        </DialogContent>
      </Dialog>
    );
  }
  return (
    // autoFocus: vaul 1.1 defaults it off, which also leaves Radix's focus trap with nothing to hold on to.
    <Drawer open={open} autoFocus onOpenChange={(o) => { if (!o) dismiss(); }} onAnimationEnd={(o) => { if (!o) finish(); }}>
      {/* `backdrop` lets page code detect an open sheet (Home pull-to-refresh) */}
      <DrawerContent aria-describedby={undefined} overlayClassName="backdrop">
        <DrawerTitle className="sr-only">{label ?? "Options"}</DrawerTitle>
        {body}
      </DrawerContent>
    </Drawer>
  );
}

/** The visible heading inside a sheet. */
export function SheetHeading({ children, className }: { children: ReactNode; className?: string }) {
  // Visual only: the sheet is already named by its (sr-only) dialog title, so don't announce it twice.
  return <div aria-hidden="true" className={cn("mt-1 mb-2 font-display text-title font-semibold", className)}>{children}</div>;
}

/** One action row in a sheet: icon, label, optional trailing content. Use `asChild`-style `href` for links. */
export function SheetOption({ icon, children, trailing, danger, className, ...rest }: React.ComponentProps<"button"> & { icon?: ReactNode; trailing?: ReactNode; danger?: boolean }) {
  return (
    <button type="button" className={cn("opt", danger && "danger", className)} {...rest}>
      {icon}<span className="min-w-0 flex-1 truncate">{children}</span>{trailing}
    </button>
  );
}

/** Tap a [n] citation → this sheet previews the source, with a way to open it (Ask, Digest, topic "What you know"). */
export function CitationSheet({ c, onClose, noun = "Source" }: { c: Citation; onClose: () => void; noun?: string }) {
  return (
    <Sheet onClose={onClose} label={`${noun} ${c.n}`}>
      <div className="flex items-center gap-3.5 pt-1 pb-4">
        <Thumb r={{ thumb_url: c.thumb_url, thumb_aspect: "portrait", kind: c.kind || "web", creator_handle: c.creator_handle, url: null, source_title: c.title }} />
        <div className="min-w-0">
          <div className="eyebrow tabular">{noun} {c.n}{c.creator_handle ? ` · ${at(c.creator_handle, c.kind)}` : ""}</div>
          <div className="mt-1 line-clamp-3 font-display text-heading font-semibold" lang={langOf(c.title)}>{c.title}</div>
        </div>
      </div>
      {c.node_id ? (
        <div className="grid gap-2">
          <p className="text-meta text-muted-foreground">Web research about something one of your saves mentions.</p>
          <Button asChild size="lg" className="w-full"><Link to={`/nodes/${c.node_id}`}>Open research</Link></Button>
          <Button asChild size="lg" variant="outline" className="w-full"><Link to={`/reels/${c.reel_id}`}>Open the save</Link></Button>
        </div>
      ) : (
        <Button asChild size="lg" className="w-full"><Link to={`/reels/${c.reel_id}`}>Open</Link></Button>
      )}
    </Sheet>
  );
}

/* ============================================================================================
 * Data hooks (TanStack Query underneath). New code: prefer `useApi(key, fn)` from lib/query.
 * ========================================================================================== */

/**
 * Legacy-shaped async hook: `{ data, error, loading, reload, setData }`. Runs on mount and whenever `deps` change
 * (data resets to null on change, so you never see the previous item). Not shared between components and no
 * background refetch — for cached, shared data use `useApi`.
 */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const qc = useQueryClient();
  const id = useId();
  const key = ["useAsync", id, ...deps];
  const q = useQuery<T | null>({
    queryKey: key, queryFn: async () => (await fn()) ?? null,
    staleTime: Infinity, gcTime: 0, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  const keyRef = useRef(key);
  keyRef.current = key;
  const setData = useCallback((v: SetStateAction<T | null>) => {
    qc.setQueryData<T | null>(keyRef.current, (prev) => (typeof v === "function" ? (v as (p: T | null) => T | null)(prev ?? null) : v));
  }, [qc]);
  const refetch = q.refetch;
  const reload = useCallback(() => { refetch(); }, [refetch]);
  return { data: (q.data ?? null) as T | null, error: errorText(q.error), loading: q.isFetching, reload, setData };
}

/** Cursor-paginated library list with an infinite-scroll sentinel. Pages are cached per `key`, so coming back is
 *  instant (the first page is quietly refreshed and merged in). */
export function usePaged(query: ListQuery, key: string) {
  const qc = useQueryClient();
  // cached per library scope (lib/scope.ts): switching vaults never shows another vault's rows
  const scope = useScope();
  const qkey = scopedKey(["paged", key], scope) as (string | { scope: string })[];
  const skey = JSON.stringify(qkey);
  const qref = useRef(query);
  qref.current = query;
  const fetchPage = (cursor: string | null) => runInScope(scope, () => api.reels({ ...qref.current, limit: 30, cursor }));
  const q = useInfiniteQuery<Page, Error, InfiniteData<Page, string | null>, (string | { scope: string })[], string | null>({
    queryKey: qkey,
    queryFn: ({ pageParam }) => fetchPage(pageParam),
    initialPageParam: null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: Infinity, gcTime: 30 * 60_000, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  const pages = q.data?.pages;
  const items = pages ? pages.flatMap((p) => p.items) : [];
  const total = pages?.length ? pages[pages.length - 1].total : null;
  const done = !!pages && !q.hasNextPage;

  const collapse = (d: InfiniteData<Page, string | null>, list: Card[], first?: Page): InfiniteData<Page, string | null> => {
    const last = d.pages[d.pages.length - 1];
    return { pages: [{ ...(first ?? last), items: list, next_cursor: last.next_cursor }], pageParams: [null] };
  };

  /** Re-fetch page 1 and merge it in, keeping pages already scrolled. */
  const refreshFirst = useCallback(async () => {
    try {
      const page = await fetchPage(null);
      qc.setQueryData<InfiniteData<Page, string | null>>(qkey, (d) =>
        d?.pages.length ? collapse(d, mergeFirstPage(d.pages.flatMap((p) => p.items), page.items), page) : { pages: [page], pageParams: [null] });
    } catch { /* keep what we have */ }
  }, [qc, skey]); // eslint-disable-line react-hooks/exhaustive-deps

  // Back to page 1 (after a retry/delete). Keeps the current rows on screen until the fresh page arrives.
  const req = useRef(0);
  const [resetting, setResetting] = useState(false);
  const [resetError, setResetError] = useState<string | null>(null);
  const refetch = q.refetch;
  const reload = useCallback(async () => {
    if (!qc.getQueryData(qkey)) { refetch(); return; }
    const my = ++req.current;
    setResetting(true);
    try {
      const page = await fetchPage(null);
      if (my === req.current) { qc.setQueryData(qkey, { pages: [page], pageParams: [null] }); setResetError(null); }
    } catch (e) { if (my === req.current) setResetError(errorText(e)); }
    finally { if (my === req.current) setResetting(false); }
  }, [qc, skey, refetch]); // eslint-disable-line react-hooks/exhaustive-deps

  const setItems = useCallback((v: SetStateAction<Card[]>) => {
    qc.setQueryData<InfiniteData<Page, string | null>>(qkey, (d) => {
      if (!d?.pages.length) return d;
      const cur = d.pages.flatMap((p) => p.items);
      return collapse(d, typeof v === "function" ? v(cur) : v);
    });
  }, [qc, skey]); // eslint-disable-line react-hooks/exhaustive-deps

  // Coming back to a cached list: show it, then quietly refresh the first page. After a reload the cache is restored
  // from this device's offline copy a moment after mount, so wait for that too (else the old list would stick).
  const restoring = useIsRestoring();
  const hadData = useRef<string | null>(null);
  useEffect(() => {
    if (restoring || hadData.current === skey) return;
    hadData.current = skey;
    if (qc.getQueryData(qkey)) refreshFirst();
  }, [skey, restoring]); // eslint-disable-line react-hooks/exhaustive-deps

  const sentinel = useRef<HTMLDivElement | null>(null);
  const { hasNextPage, isFetchingNextPage, isFetching, fetchNextPage } = q;
  useEffect(() => {
    const el = sentinel.current;
    if (!el || !hasNextPage) return;
    const io = new IntersectionObserver((es) => {
      if (es[0].isIntersecting && !isFetchingNextPage && !isFetching) fetchNextPage();
    }, { rootMargin: "400px" });
    io.observe(el);
    return () => io.disconnect();
  }, [hasNextPage, isFetchingNextPage, isFetching, fetchNextPage, items.length]);

  return {
    items, total, done, sentinel, reload, refreshFirst, setItems,
    loading: q.isLoading || q.isFetchingNextPage || resetting,
    error: resetError ?? errorText(q.error),
  };
}

/** Polls /api/stats; returns a calm one-line health summary (or null when all is quiet). */
export function useHealth(outboxCount: number) {
  const s = useApi(["stats"], () => api.stats(), { refetchInterval: 10_000, retry: false, staleTime: 5_000 });
  if (s.isError) {
    const where = hostLabel();
    return { kind: "warn" as const, text: outboxCount ? `${where} unreachable · ${outboxCount} waiting on this phone` : `${where} unreachable — new shares will wait on this phone` };
  }
  const d = s.data;
  if (!d) return null;
  if (!d.worker_alive) return { kind: "bad" as const, text: `Processing paused — the worker on ${serverName()} isn't running` };
  if (outboxCount) return { kind: "warn" as const, text: `${outboxCount} share${outboxCount > 1 ? "s" : ""} waiting on this phone` };
  if (d.processing) return { kind: "ok" as const, text: `${hostLabel()} online · ${d.processing} processing` };
  return null;
}

/** The health pill under the Today header. */
export function Health({ h }: { h: { kind: string; text: string } | null }) {
  if (!h) return null;
  return (
    <div role="status" className="health inline-flex w-fit max-w-full items-center gap-2 rounded-full bg-muted py-1.5 pr-3.5 pl-3 text-meta font-semibold text-foreground/80">
      <i className={cn("size-[7px] flex-none rounded-full",
        h.kind === "bad" ? "bg-destructive" : h.kind === "warn" ? "bg-t-tangerine" : "animate-blink bg-success")} />
      <span className="min-w-0">{h.text}</span>
    </div>
  );
}
