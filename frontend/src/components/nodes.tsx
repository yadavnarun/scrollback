import { Link } from "react-router-dom";
import {
  BookOpen, Building2, CalendarDays, CircleCheck, CircleDashed, CircleHelp, CircleSlash, FileText, Film, Lightbulb, MapPin, Quote, UserRound, Wrench,
  type LucideIcon,
} from "lucide-react";
import type { NodeCard, NodeKind, Verdict } from "../lib/api";
import { cn } from "../lib/utils";

/** Deeper's researched things: shared bits for the item page's section and the node page. */

export const NODE_ICON: Record<NodeKind, LucideIcon> = {
  paper: FileText, book: BookOpen, person: UserRound, organization: Building2, tool: Wrench, concept: Lightbulb,
  claim: Quote, event: CalendarDays, place: MapPin, media: Film,
};

export const NODE_LABEL: Record<NodeKind, string> = {
  paper: "Paper", book: "Book", person: "Person", organization: "Organisation", tool: "Tool", concept: "Idea",
  claim: "Claim", event: "Event", place: "Place", media: "Media",
};

const VERDICT: Record<Verdict, { label: string; icon: LucideIcon; tone: string }> = {
  supports: { label: "Checks out", icon: CircleCheck, tone: "text-success" },
  nuances: { label: "More to it", icon: CircleDashed, tone: "text-primary" },
  contradicts: { label: "Sources disagree", icon: CircleSlash, tone: "text-destructive" },
  unclear: { label: "Not covered by sources", icon: CircleHelp, tone: "text-muted-foreground" },
};

export function NodeGlyph({ kind, className }: { kind: NodeKind; className?: string }) {
  const I = NODE_ICON[kind] ?? Lightbulb;
  return (
    <span aria-hidden className={cn("grid size-9 flex-none place-items-center rounded-xl bg-muted text-foreground/80 [&_svg]:size-[18px]", className)}>
      <I />
    </span>
  );
}

/** How the sources compare with what the save said. "unclear" is only worth a line when there's a note. */
export function Check({ check, className }: { check: { verdict: Verdict; note: string } | null | undefined; className?: string }) {
  if (!check || (check.verdict === "unclear" && !check.note)) return null;
  const v = VERDICT[check.verdict] ?? VERDICT.unclear;
  const I = v.icon;
  return (
    <p className={cn("flex gap-1.5 text-sm leading-5", className)}>
      <I aria-hidden className={cn("mt-px size-4 flex-none", v.tone)} />
      <span><b className={cn("font-semibold", v.tone)}>{v.label}.</b>{" "}
        <span className="text-muted-foreground">{check.note.replace(/\s*\[\d+\]/g, "")}</span></span>
    </p>
  );
}

export function nodeMeta(n: NodeCard): string {
  return [NODE_LABEL[n.kind] ?? n.kind, n.year, n.sources ? `${n.sources} source${n.sources === 1 ? "" : "s"}` : null]
    .filter(Boolean).join(" · ");
}

const RULED = "relative [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) [&+&]:before:left-(--gutter) [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

/** One node as a tappable row (inside a <List>). */
export function NodeRow({ n, children, compact }: { n: NodeCard; children?: React.ReactNode; compact?: boolean }) {
  return (
    <Link to={`/nodes/${n.id}`} viewTransition
      className={cn(RULED, "flex gap-3 px-(--gutter) py-3.5 transition-colors active:bg-muted/70 hover:bg-muted/40")}>
      <NodeGlyph kind={n.kind} className={compact ? "size-8" : undefined} />
      <div className="min-w-0 flex-1">
        <div className="eyebrow">{nodeMeta(n)}</div>
        <div className="mt-0.5 font-display text-[17px] leading-[22px] font-semibold tracking-[-0.014em] text-pretty">{n.name}</div>
        {n.summary && !compact && (
          <p className="mt-1 line-clamp-2 font-serif text-[15px] leading-[22px] text-muted-foreground">{n.summary.replace(/\s*\[\d+\]/g, "")}</p>
        )}
        {children}
      </div>
    </Link>
  );
}
