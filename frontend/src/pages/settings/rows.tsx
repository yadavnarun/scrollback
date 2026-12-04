/** Settings building blocks: icon rows, status badges, inline code. Shared by every Settings screen. */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

export type Tone = "ok" | "bad" | "warn" | "idle";
const BADGE: Record<Tone, string> = { ok: "text-success", bad: "text-destructive", warn: "tc-tangerine text-(--tc-ink)", idle: "text-subtle-foreground" };
const DOT: Record<Tone, string> = { ok: "bg-success", bad: "bg-destructive", warn: "tc-tangerine bg-(--tc)", idle: "bg-subtle-foreground/60" };

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={cn("inline-flex flex-none items-center gap-1.5 text-meta font-semibold", BADGE[tone])}>
      <i className={cn("size-[7px] rounded-full", DOT[tone])} />{children}
    </span>
  );
}

/** Inline text link in a row's detail: looks like text, keeps a 44px tall hit area. */
export const INLINE_LINK = "relative -my-[3px] py-[3px] font-semibold underline underline-offset-2 after:absolute after:-inset-x-1 after:-inset-y-2.5 after:content-['']";

export const ROW = "relative flex gap-3.5 px-(--gutter) py-3.5 [&+&]:before:absolute [&+&]:before:top-0 [&+&]:before:right-(--gutter) " +
  "[&+&]:before:left-[calc(var(--gutter)+50px)] [&+&]:before:border-t [&+&]:before:border-border [&+&]:before:content-['']";

/** A settings row: icon tile · title (+ status on the right) · one or two lines of detail · optional actions. */
export function Row({ icon, title, badge, children, actions, to, id }: {
  icon: ReactNode; title: string; badge?: ReactNode; children?: ReactNode; actions?: ReactNode; to?: string; id?: string;
}) {
  const body = (
    <>
      <span className="grid size-9 flex-none place-items-center rounded-[10px] bg-muted text-muted-foreground [&_svg]:size-[18px]">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="flex min-h-9 items-center gap-3">
          <span className="min-w-0 flex-1 text-[15.5px] font-semibold text-foreground">{title}</span>
          {badge}
          {to && <ChevronRight className="size-[18px] flex-none text-subtle-foreground" />}
        </div>
        {children && <div className="-mt-1 text-sm leading-5 text-muted-foreground text-pretty">{children}</div>}
        {actions && <div className="mt-2.5 flex flex-wrap gap-2">{actions}</div>}
      </div>
    </>
  );
  return to
    ? <Link id={id} to={to} className={cn(ROW, "transition-colors hover:bg-muted/40 active:bg-muted/70")}>{body}</Link>
    : <div id={id} className={ROW}>{body}</div>;
}

export function Rows({ children }: { children: ReactNode }) {
  return <div className="-mx-(--gutter)">{children}</div>;
}

export function Code({ children }: { children: ReactNode }) {
  return <code className="rounded-[5px] bg-muted px-1 py-px font-mono text-[12.5px] whitespace-nowrap text-foreground/85">{children}</code>;
}

