import {
  ArrowUp, ArrowUpRight, AudioLines, Bookmark, Calendar, Check, ChevronLeft, ChevronRight, Ellipsis, FileText, Globe, History, House, Image,
  LayoutGrid, MessageCircle, Play, Plus, RotateCw, Search, Settings, Sparkles, Star, StickyNote, Tag, Trash2,
  TriangleAlert, User, Video, X, type LucideIcon, type LucideProps,
} from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Icons. New code imports lucide-react directly (`import { Search } from "lucide-react"`).
 * `<Icon name>` stays for (a) existing pages and (b) data-driven names such as a save's `kind` or a creator's
 * `platform`, which need the brand glyphs below that lucide doesn't ship.
 */
const LUCIDE: Record<string, LucideIcon> = {
  home: House, browse: LayoutGrid, search: Search, ask: MessageCircle, gear: Settings, back: ChevronLeft, chev: ChevronRight,
  close: X, more: Ellipsis, plus: Plus, send: ArrowUp, play: Play, star: Star, check: Check, external: ArrowUpRight,
  trash: Trash2, retry: RotateCw, alert: TriangleAlert, history: History, spark: Sparkles, calendar: Calendar, user: User,
  tag: Tag, bookmark: Bookmark, web: Globe, image: Image, video: Video, note: StickyNote,
  document: FileText, audio: AudioLines,
};

/** Brand / source glyphs (24px grid, 1.75 stroke to sit with lucide). */
const BRAND: Record<string, string> = {
  instagram: "M7.5 3h9A4.5 4.5 0 0 1 21 7.5v9a4.5 4.5 0 0 1-4.5 4.5h-9A4.5 4.5 0 0 1 3 16.5v-9A4.5 4.5 0 0 1 7.5 3zM12 8.2a3.8 3.8 0 1 0 0 7.6 3.8 3.8 0 0 0 0-7.6zM17.3 6.7h.01",
  youtube: "M2.8 8.3c.1-1.6 1.3-2.8 2.9-2.9C7.6 5.2 9.8 5 12 5s4.4.2 6.3.4c1.6.1 2.8 1.3 2.9 2.9.1 1.2.2 2.4.2 3.7s-.1 2.5-.2 3.7c-.1 1.6-1.3 2.8-2.9 2.9-1.9.2-4.1.4-6.3.4s-4.4-.2-6.3-.4c-1.6-.1-2.8-1.3-2.9-2.9C2.7 14.5 2.6 13.3 2.6 12s.1-2.5.2-3.7zM10 9.2v5.6l4.8-2.8z",
  // the note: a round head, a stem, and the flag curling off its top
  tiktok: "M9.7 10.6a4.7 4.7 0 1 0 4.2 4.7V3c.4 3 2.7 5.2 5.8 5.4",
  x: "M4 4h4.2L20 20h-4.2zM19.6 4l-6.4 7.1M4.4 20l6.4-7.1",
  reddit: "M12 8.5c4.4 0 8 2.4 8 5.4S16.4 19.3 12 19.3s-8-2.4-8-5.4 3.6-5.4 8-5.4zM12 8.5l1.3-4.3 4.2 1M18.5 5.2h.01M9 13.2h.01M15 13.2h.01M9.4 16c1.6.8 3.6.8 5.2 0",
  // a butterfly: two wings a side, mirrored about x=12
  bluesky: "M12 11.5C10.5 8.2 6.6 3.8 4.2 4.6 2.6 5.1 3.2 9.4 4.4 10.9c1.1 1.4 3.3 1.6 4.9 1.3-2.3.6-4.6 1.8-3.4 4 1.6 2.9 4.6 1.8 6.1-2.4 1.5 4.2 4.5 5.3 6.1 2.4 1.2-2.2-1.1-3.4-3.4-4 1.6.3 3.8.1 4.9-1.3 1.2-1.5 1.8-5.8.2-6.3-2.4-.8-6.3 3.6-7.8 6.9z",
  hn: "M4.5 3.5h15a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1zM8 7.5l4 5.2 4-5.2M12 12.7V17",
};

export function Icon({ name, filled = false, className, ...rest }: { name: string; filled?: boolean; className?: string } & Omit<LucideProps, "ref">) {
  const L = LUCIDE[name];
  if (L) return <L aria-hidden strokeWidth={1.75} fill={filled ? "currentColor" : "none"} className={cn("shrink-0", className)} {...rest} />;
  const d = BRAND[name] ?? null;
  if (!d) return <Globe aria-hidden strokeWidth={1.75} className={cn("shrink-0", className)} {...rest} />;
  return (
    <svg viewBox="0 0 24 24" fill={filled ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.75" strokeLinecap="round"
      strokeLinejoin="round" aria-hidden width="24" height="24" className={cn("shrink-0", className)}>
      <path d={d} />
    </svg>
  );
}
