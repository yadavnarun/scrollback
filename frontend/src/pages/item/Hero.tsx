import { useEffect, useRef, useState, type ReactNode } from "react";
import { Play } from "lucide-react";
import { Icon } from "../../components/kit";
import { Carousel, CarouselContent, CarouselItem, type CarouselApi } from "../../components/ui/carousel";
import type { ReelCard } from "../../lib/api";
import { fmtDuration, type ItemDetail } from "../../lib/item";
import { kindLabel } from "../../lib/share";
import { cn } from "../../lib/utils";

export type Seek = { t: number; n: number } | null;

/** Does this save have a picture or video of its own (or a thumbnail while it loads)? */
export const hasMedia = (card: ReelCard, r: ItemDetail | null) => Boolean(r?.video_url || r?.image_urls.length || card.thumb_url);

/* Full-bleed on phones; from tablet up it sits inside the column as a rounded panel (sticky, left, on desktop). */
const FRAME = "relative isolate -mx-(--gutter) grid place-items-center overflow-hidden bg-muted md:mx-0 md:mt-2 md:rounded-2xl xl:mt-0";
const CAP = "h-[min(58svh,500px)] xl:h-[min(calc(100dvh-150px),720px)]";

/** A blurred, darkened copy of the picture behind it, so any shape fills the frame without letterbox bars. */
function Backdrop({ src }: { src: string }) {
  return <div aria-hidden className="absolute -inset-8 -z-10 scale-110 bg-cover bg-center blur-[30px] brightness-[.55] saturate-[1.15]"
    style={{ backgroundImage: `url(${src})` }} />;
}

/** Small ink slip in the corner of the media: source glyph and duration. */
function Badge({ kind, children }: { kind: string; children?: ReactNode }) {
  return (
    <span className="pointer-events-none absolute bottom-3 left-3 z-10 inline-flex h-7 items-center gap-1.5 rounded-lg bg-black/55 px-2 text-[12.5px] font-semibold text-white tabular [&_svg]:size-3.5">
      <Icon name={kind} />{children}
    </span>
  );
}

/** Media at the top of the item page: video (tap to play, seekable from key points), screenshots, or the cover. */
export function Hero({ card, r, seek }: { card: ReelCard; r: ItemDetail | null; seek: Seek }) {
  const [playing, setPlaying] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const pending = useRef<number | null>(null);
  useEffect(() => {
    if (!seek) return;
    if (video.current) { video.current.currentTime = seek.t; video.current.play().catch(() => {}); }
    else { pending.current = seek.t; setPlaying(true); }
  }, [seek]);

  const aspect = card.thumb_aspect || "portrait";
  const shape = aspect === "landscape" ? "aspect-video max-h-[min(58svh,500px)] xl:max-h-none" : CAP;
  const dur = fmtDuration(r?.duration_s);
  // a document's first page / an episode's cover: say what file it is ("PDF", "MP3 · 42:10")
  const label = [card.file_type, dur].filter(Boolean).join(" · ") || null;

  if (r?.video_url) {
    if (playing) {
      return (
        <div id="item-media" className={cn(FRAME, "bg-black")}>
          <video ref={video} src={r.video_url} controls autoPlay playsInline poster={card.thumb_url || undefined}
            className="max-h-[min(78svh,720px)] w-full bg-black xl:max-h-[calc(100dvh-150px)]"
            onLoadedMetadata={(e) => { if (pending.current != null) { e.currentTarget.currentTime = pending.current; pending.current = null; } }} />
        </div>
      );
    }
    return (
      <div id="item-media" className={cn(FRAME, shape)}>
        {card.thumb_url && <Backdrop src={card.thumb_url} />}
        {card.thumb_url
          ? <img src={card.thumb_url} alt="" className={cn("h-full object-cover", aspect === "landscape" ? "w-full" : "aspect-[9/16]")} />
          : <div className="h-full" />}
        <button aria-label="Play video" onClick={() => setPlaying(true)}
          className="group absolute inset-0 z-10 grid place-items-center outline-none">
          <span className="grid size-16 place-items-center rounded-full bg-black/50 text-white shadow-float ring-1 ring-white/20 transition-transform duration-150 ease-out-quint group-hover:scale-105 group-active:scale-[0.92] group-focus-visible:ring-2 group-focus-visible:ring-white">
            <Play className="ml-1 size-7" fill="currentColor" strokeWidth={1.5} />
          </span>
        </button>
        <Badge kind={card.kind}>{dur}</Badge>
      </div>
    );
  }

  if (r?.image_urls.length) return <Gallery urls={r.image_urls} kind={card.kind} />;

  // Still loading (or no media of its own): the list's thumbnail, so the page appears instantly.
  if (card.thumb_url) {
    // a document's first page is shown whole, like a sheet of paper on the blurred backdrop (never cropped)
    const page = card.kind === "document";
    return (
      <div id="item-media" className={cn(FRAME, page ? CAP : shape)}>
        <Backdrop src={card.thumb_url} />
        {page
          ? <div className="grid size-full place-items-center p-5"><img src={card.thumb_url} alt="" className="max-h-full max-w-full rounded-md object-contain shadow-float" /></div>
          : <img src={card.thumb_url} alt="" className={cn("h-full object-cover", aspect === "landscape" ? "w-full" : "aspect-[9/16]")} />}
        <Badge kind={card.kind}>{label}</Badge>
      </div>
    );
  }
  return null;
}

/** Screenshots: one swipeable frame per image, with a numbered strip to jump between them. Tap opens the original. */
function Gallery({ urls, kind }: { urls: string[]; kind: string }) {
  const [api, setApi] = useState<CarouselApi>();
  const [at, setAt] = useState(0);
  useEffect(() => {
    if (!api) return;
    const on = () => setAt(api.selectedScrollSnap());
    on(); api.on("select", on);
    return () => { api.off("select", on); };
  }, [api]);
  const many = urls.length > 1;
  return (
    <div id="item-media">
      <Carousel setApi={setApi} className={cn(FRAME, CAP, "block")} aria-label="Images">
        <Backdrop src={urls[at] ?? urls[0]} />
        <CarouselContent className="ml-0 h-full" style={{ height: "100%" }}>
          {urls.map((u, i) => (
            <CarouselItem key={i} className="grid h-[min(58svh,500px)] place-items-center pl-0 xl:h-[min(calc(100dvh-150px),720px)]">
              <a href={u} target="_blank" rel="noreferrer" aria-label={`Open image ${i + 1}`} className="grid size-full place-items-center p-4">
                <img src={u} alt="" loading={i ? "lazy" : undefined} className="max-h-full max-w-full rounded-md object-contain shadow-float" />
              </a>
            </CarouselItem>
          ))}
        </CarouselContent>
        <Badge kind={kind}>{many && <span>{at + 1}/{urls.length}</span>}</Badge>
      </Carousel>
      {many && (
        <div className="no-scrollbar -mx-(--gutter) mt-3 flex gap-2 overflow-x-auto px-(--gutter) md:mx-0 md:px-0" role="tablist" aria-label="Choose image">
          {urls.map((u, i) => (
            <button key={i} role="tab" aria-selected={i === at} aria-label={`Image ${i + 1}`} onClick={() => api?.scrollTo(i)}
              className={cn("relative size-14 flex-none overflow-hidden rounded-[10px] bg-muted press ring-offset-2 ring-offset-background transition-[box-shadow,opacity]",
                i === at ? "ring-2 ring-foreground" : "opacity-70 hover:opacity-100")}>
              <img src={u} alt="" loading="lazy" className="size-full object-cover" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** For saves with no picture (threads, posts, articles, saved answers): a typeset masthead on paper tinted by the
 *  source's hue — the big sibling of the list's specimen tile. The title sits inside it. */
export function Masthead({ card, children }: { card: ReelCard; children: ReactNode }) {
  const host = sourceHost(card);
  return (
    <div className={cn("relative -mx-(--gutter) overflow-hidden px-(--gutter) pt-10 pb-7 md:mx-0 md:mt-2 md:rounded-2xl md:px-7 md:pt-11", `k-${card.kind}`,
      "bg-[color-mix(in_oklab,var(--kh,var(--t-slate))_9%,var(--background))]")}>
      {/* the hue tab: a dash clear of the sticky top bar on phones, a folder tab on the rounded panel from tablet up */}
      <i aria-hidden className="absolute top-4 left-(--gutter) h-[5px] w-9 rounded-full bg-(--kh,var(--t-slate)) md:top-0 md:left-7 md:rounded-t-none md:rounded-b-[4px]" />
      <span aria-hidden className="pointer-events-none absolute -right-6 -bottom-8 rotate-[-8deg] text-[color-mix(in_oklab,var(--kh,var(--t-slate))_16%,transparent)] [&_svg]:size-44 [&_svg]:stroke-[1.25]">
        <Icon name={card.kind} />
      </span>
      <div className="relative mb-3 flex items-center gap-2 text-meta font-semibold text-[color-mix(in_oklab,var(--kh,var(--t-slate))_62%,var(--foreground))] [&_svg]:size-4">
        <Icon name={card.kind} /><span>{kindLabel(card.kind)}</span>
        {card.file_type && <><span aria-hidden className="text-subtle-foreground">·</span><span>{card.file_type}</span></>}
        {host && <><span aria-hidden className="text-subtle-foreground">·</span><span className="truncate font-medium">{host}</span></>}
      </div>
      <div className="relative">{children}</div>
    </div>
  );
}

/** Where a text save lives (subreddit or site), shown once in the masthead. */
export function sourceHost(card: Pick<ReelCard, "kind" | "creator_handle" | "url">): string | null {
  if (card.kind === "reddit" && card.creator_handle?.startsWith("r/")) return card.creator_handle;
  if (!card.url) return null;
  try { return new URL(card.url).hostname.replace(/^www\./, ""); } catch { return null; }
}
