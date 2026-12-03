/**
 * Inline illustrations for setup steps: simplified, token-coloured mocks of the browser / OS UI the user has to find.
 * All decorative (aria-hidden) — the step text carries the instruction. The thing to tap is ringed in ink.
 */
import type { ReactNode } from "react";
import {
  ArrowLeft, ArrowRight, BookOpen, Check, ChevronRight, Copy, Download, Ellipsis, EllipsisVertical, Globe, History, Lock,
  Mail, Menu, MessageCircle, MonitorDown, Plus, Puzzle, RotateCw, Send, Share, SquarePlus, Star, Copy as Tabs,
} from "lucide-react";
import { Mark } from "@/components/kit";
import { cn } from "@/lib/utils";

function Frame({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div aria-hidden className={cn("relative w-full max-w-[320px] overflow-hidden rounded-[22px] border border-border bg-background text-foreground shadow-card select-none", className)}>
      {children}
    </div>
  );
}

/** Ring + a soft tap pulse around the thing to press. */
function Target({ children, className, round = false }: { children: ReactNode; className?: string; round?: boolean }) {
  return (
    <span className={cn("relative inline-flex ring-2 ring-foreground ring-offset-2 ring-offset-background", round ? "rounded-full" : "rounded-lg", className)}>
      {children}
      <span className="pointer-events-none absolute -right-1.5 -bottom-1.5 grid size-4 place-items-center">
        <span className="absolute inset-0 animate-ping rounded-full bg-foreground/25 [animation-duration:1.8s]" />
        <span className="size-2.5 rounded-full border-2 border-background bg-foreground" />
      </span>
    </span>
  );
}

const Bar = ({ w, className }: { w: string; className?: string }) => <span className={cn("block h-2 rounded-full bg-foreground/10", className)} style={{ width: w }} />;

function Url({ children = "scrollback.home" }: { children?: ReactNode }) {
  return (
    <span className="flex h-8 min-w-0 flex-1 items-center gap-1.5 rounded-full bg-muted px-3 text-[12px] text-muted-foreground">
      <Lock className="size-3 flex-none" /><span className="truncate">{children}</span>
    </span>
  );
}

/* --------------------------------------------------------------------------------------------- Android */

export type MenuSpec = { where: "top" | "bottom"; trigger: "dots" | "menu" | "ellipsis"; items: { label: string; icon?: ReactNode }[]; target: string };

/** Browser menu with the install item ringed (Chrome / Edge / Samsung / Firefox on Android). */
export function AndroidMenuArt({ spec }: { spec: MenuSpec }) {
  const TriggerIcon = spec.trigger === "dots" ? EllipsisVertical : spec.trigger === "menu" ? Menu : Ellipsis;
  const trigger = <Target round><span className="grid size-8 place-items-center"><TriggerIcon className="size-[18px]" /></span></Target>;
  const menu = (
    <div className={cn("absolute right-3 w-[190px] rounded-2xl border border-border bg-popover py-1.5 shadow-float", spec.where === "top" ? "top-[54px]" : "bottom-[58px]")}>
      {spec.items.map((it) => {
        const row = <span className="flex h-9 w-full items-center gap-2.5 px-3 text-[13px] font-medium">{it.icon ?? <span className="size-4" />}{it.label}</span>;
        return it.label === spec.target
          ? <div key={it.label} className="px-1.5 py-0.5"><Target className="w-full bg-muted">{row}</Target></div>
          : <div key={it.label} className="px-1.5 text-muted-foreground">{row}</div>;
      })}
    </div>
  );
  return (
    <Frame className="h-[264px]">
      {spec.where === "top" && <div className="flex items-center gap-2 border-b border-border px-3 py-2.5"><Url />{trigger}</div>}
      <div className="space-y-2.5 px-4 pt-4">
        <Bar w="58%" className="h-3 bg-foreground/15" /><Bar w="92%" /><Bar w="84%" /><Bar w="40%" />
      </div>
      {menu}
      {spec.where === "bottom" && (
        <div className="absolute inset-x-0 bottom-0 flex items-center justify-between border-t border-border bg-background px-4 py-2 text-muted-foreground">
          <ArrowLeft className="size-[18px]" /><ArrowRight className="size-[18px]" /><Globe className="size-[18px]" /><Tabs className="size-[18px]" />{trigger}
        </div>
      )}
    </Frame>
  );
}

function AppIcon({ label, icon, tint, target }: { label: string; icon?: ReactNode; tint?: string; target?: boolean }) {
  const glyph = icon
    ? <span className={cn("grid size-11 place-items-center rounded-full", tint)}>{icon}</span>
    : <Mark className="size-11 rounded-full" />;
  return (
    <span className="flex w-[60px] flex-col items-center gap-1.5">
      {target ? <Target round>{glyph}</Target> : glyph}
      <span className={cn("text-[11px] leading-none", target ? "font-semibold text-foreground" : "text-muted-foreground")}>{label}</span>
    </span>
  );
}

/** Android share sheet with Scrollback among the apps. */
export function AndroidShareArt() {
  return (
    <Frame className="h-[250px]">
      <div className="space-y-2.5 px-4 pt-4 opacity-60">
        <Bar w="70%" className="h-3" /><Bar w="90%" />
      </div>
      <div className="absolute inset-x-0 bottom-0 rounded-t-[20px] border-t border-border bg-popover px-4 pt-2 pb-4 shadow-float">
        <span className="mx-auto mb-3 block h-1 w-8 rounded-full bg-foreground/15" />
        <div className="mb-4 flex items-center gap-2.5">
          <span className="tc-orchid h-11 w-9 flex-none rounded-md bg-(--tc)/25" />
          <span className="min-w-0">
            <span className="block truncate text-[13px] font-semibold">The 3‑beat hook, explained</span>
            <span className="block truncate text-[11px] text-muted-foreground">instagram.com/reel/…</span>
          </span>
        </div>
        <div className="flex justify-between">
          <AppIcon label="Messages" tint="bg-t-sky/20 text-(--t-sky)" icon={<MessageCircle className="size-5" />} />
          <AppIcon label="Gmail" tint="bg-t-coral/15 text-(--t-coral)" icon={<Mail className="size-5" />} />
          <AppIcon label="Scrollback" target />
          <AppIcon label="Telegram" tint="bg-t-mint/20 text-(--t-mint)" icon={<Send className="size-5" />} />
        </div>
      </div>
    </Frame>
  );
}

/* --------------------------------------------------------------------------------------------- iOS */

/** Safari (bottom toolbar) or Chrome/Edge/Firefox on iOS (share in the address bar). */
export function IosShareArt({ browser }: { browser: "safari" | "other" }) {
  const share = <Target round><span className="grid size-8 place-items-center"><Share className="size-[18px]" /></span></Target>;
  return (
    <Frame className="h-[220px]">
      {browser === "other" && <div className="flex items-center gap-2 border-b border-border px-3 py-2.5"><Url />{share}</div>}
      <div className="space-y-2.5 px-4 pt-4">
        <Bar w="64%" className="h-3 bg-foreground/15" /><Bar w="94%" /><Bar w="80%" /><Bar w="50%" />
      </div>
      {browser === "safari" && (
        <div className="absolute inset-x-0 bottom-0 border-t border-border bg-background px-3 pt-2 pb-3">
          <div className="mb-2.5 flex items-center gap-2"><Url /></div>
          <div className="flex items-center justify-between px-2 text-muted-foreground">
            <ArrowLeft className="size-[18px]" /><ArrowRight className="size-[18px]" />{share}<BookOpen className="size-[18px]" /><Tabs className="size-[18px]" />
          </div>
        </div>
      )}
    </Frame>
  );
}

/** iOS share sheet action list with "Add to Home Screen" ringed. */
export function IosAddArt() {
  const rows: { label: string; icon: ReactNode; target?: boolean }[] = [
    { label: "Copy", icon: <Copy className="size-4" /> },
    { label: "Add to Favourites", icon: <Star className="size-4" /> },
    { label: "Add to Home Screen", icon: <SquarePlus className="size-4" />, target: true },
    { label: "Find on Page", icon: <History className="size-4" /> },
  ];
  return (
    <Frame className="h-[236px] bg-muted/50">
      <div className="absolute inset-x-0 bottom-0 rounded-t-[20px] bg-popover px-3 pt-3 pb-3 shadow-float">
        <div className="mb-3 flex items-center gap-2.5 px-1">
          <Mark className="size-9 rounded-[10px]" />
          <span className="min-w-0">
            <span className="block text-[13px] font-semibold">Scrollback</span>
            <span className="block text-[11px] text-muted-foreground">scrollback.home</span>
          </span>
        </div>
        <div className="overflow-hidden rounded-xl bg-muted/70">
          {rows.map((r) => {
            const row = <span className="flex h-10 w-full items-center justify-between px-3 text-[13px] font-medium">{r.label}{r.icon}</span>;
            return r.target
              ? <div key={r.label} className="bg-background p-1"><Target className="w-full">{row}</Target></div>
              : <div key={r.label} className="border-b border-border/70 text-muted-foreground last:border-0">{row}</div>;
          })}
        </div>
      </div>
    </Frame>
  );
}

/** The Apple Shortcut, as the Shortcuts editor shows its actions. */
export function ShortcutArt({ endpoint }: { endpoint: string }) {
  const Token = ({ children, hue }: { children: ReactNode; hue: string }) =>
    <span className={cn(hue, "mx-0.5 inline-flex items-center rounded-md bg-(--tc)/18 px-1.5 py-px font-semibold text-(--tc-ink)")}>{children}</span>;
  const Action = ({ hue, icon, children }: { hue: string; icon: ReactNode; children: ReactNode }) => (
    <div className="flex gap-2.5 rounded-xl bg-card p-3 text-[12.5px] leading-5 shadow-card">
      <span className={cn(hue, "grid size-6 flex-none place-items-center rounded-md bg-(--tc) text-background [&_svg]:size-3.5")}>{icon}</span>
      <div className="min-w-0">{children}</div>
    </div>
  );
  return (
    <div aria-hidden className="w-full max-w-[360px] space-y-2 rounded-[22px] bg-muted/70 p-3 select-none">
      <Action hue="tc-slate" icon={<Share strokeWidth={2.5} />}>Receive <Token hue="tc-sky">URLs</Token> and <Token hue="tc-sky">Text</Token> input from <Token hue="tc-sky">Share Sheet</Token></Action>
      <Action hue="tc-mint" icon={<Globe strokeWidth={2.5} />}>
        Get contents of <Token hue="tc-sky"><span className="max-w-[150px] truncate">{endpoint}</span></Token>
        <div className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[11.5px] text-muted-foreground">
          <span>Method</span><span className="font-semibold text-foreground">POST</span>
          <span>Header</span><span className="truncate"><b className="text-foreground">Authorization</b> · Bearer <i>your code</i></span>
          <span>Body</span><span>JSON · <b className="text-foreground">text</b> = <Token hue="tc-orchid">Shortcut Input</Token></span>
        </div>
      </Action>
      <Action hue="tc-tangerine" icon={<Check strokeWidth={3} />}>Show notification <Token hue="tc-sky">Saved to Scrollback</Token></Action>
    </div>
  );
}

/* --------------------------------------------------------------------------------------------- Desktop */

function DesktopChrome({ children, right }: { children?: ReactNode; right: ReactNode }) {
  return (
    <div className="flex items-center gap-2 border-b border-border bg-muted/50 px-3 py-2.5">
      <span className="flex gap-1.5 pr-1"><i className="size-2.5 rounded-full bg-foreground/15" /><i className="size-2.5 rounded-full bg-foreground/15" /><i className="size-2.5 rounded-full bg-foreground/15" /></span>
      <RotateCw className="size-3.5 flex-none text-muted-foreground" />
      <Url>{children}</Url>
      {right}
    </div>
  );
}

/** Toolbar with the Scrollback extension button and its "saved" popover. */
export function ExtensionArt() {
  return (
    <Frame className="h-[196px] max-w-[420px]">
      <DesktopChrome right={<>
        <Puzzle className="size-4 flex-none text-muted-foreground" />
        <Target><Mark className="size-7 rounded-lg" /></Target>
      </>}>instagram.com/reel/C9x…</DesktopChrome>
      <div className="space-y-2.5 p-4"><Bar w="48%" className="h-3 bg-foreground/15" /><Bar w="86%" /><Bar w="70%" /></div>
      <div className="absolute top-[54px] right-3 w-[208px] rounded-2xl border border-border bg-popover p-3 shadow-float">
        <div className="flex items-center gap-2 text-[13px] font-semibold"><Check className="size-4 text-success" strokeWidth={2.5} />Saved to Scrollback</div>
        <div className="mt-1 text-[11.5px] leading-4 text-muted-foreground">It'll be understood and filed in a minute.</div>
      </div>
    </Frame>
  );
}

/** Address bar with the "install app" icon ringed (Chrome / Edge desktop). */
export function DesktopInstallArt() {
  return (
    <Frame className="h-[150px] max-w-[420px]">
      <DesktopChrome right={<span className="-ml-10 mr-1"><Target><span className="grid size-6 place-items-center bg-muted"><MonitorDown className="size-3.5" /></span></Target></span>} />
      <div className="space-y-2.5 p-4"><Bar w="40%" className="h-3 bg-foreground/15" /><Bar w="78%" /><Bar w="62%" /></div>
    </Frame>
  );
}

export const MENU_ICONS = { plus: <Plus className="size-4" />, download: <Download className="size-4" />, chevron: <ChevronRight className="size-4" />, home: <SquarePlus className="size-4" /> };
