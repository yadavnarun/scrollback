import { useState } from "react";
import { Collapsible } from "radix-ui";
import { ChevronDown, FileText } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { langOf, sourceTabs, type ItemDetail } from "../../lib/item";
import { cn } from "../../lib/utils";
import { fmtTime } from "../../lib/ux";
import { PagedText } from "./Document";

/** Transcript, on-screen text, caption and body text — one collapsed drawer with tabs. */
export function SourceDrawer({ r, onSeek }: { r: ItemDetail; onSeek?: (t: number) => void }) {
  const tabs = sourceTabs(r);
  const [open, setOpen] = useState(false);
  const [k, setK] = useState<string>(tabs[0]?.k ?? "");
  if (!tabs.length) return null;
  const cur = tabs.find((t) => t.k === k) ?? tabs[0];

  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} className="mt-9 border-y border-border">
      <Collapsible.Trigger className="group flex min-h-[60px] w-full items-center gap-3 text-left active:opacity-70">
        <FileText className="size-[18px] flex-none text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <span className="block font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">The source, word for word</span>
          <span className="block truncate text-meta text-muted-foreground">{tabs.map((t) => t.label.split(" · ")[0]).join(" · ")}</span>
        </span>
        <ChevronDown className="size-[18px] flex-none text-subtle-foreground transition-transform duration-200 ease-out-quint group-data-[state=open]:rotate-180" />
      </Collapsible.Trigger>
      <Collapsible.Content className="overflow-hidden data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down">
        <Tabs value={cur.k} onValueChange={setK} className="gap-0 pb-2">
          {tabs.length > 1 && (
            <TabsList className="no-scrollbar mb-1 h-10! w-full justify-start overflow-x-auto rounded-xl">
              {tabs.map((t) => <TabsTrigger key={t.k} value={t.k} className="flex-none rounded-[9px] px-3 text-[13.5px] font-semibold">{t.label}</TabsTrigger>)}
            </TabsList>
          )}
          {tabs.map((t) => {
            const segs = t.k === "tr" ? r.transcript_segments : [];
            const lang = t.k === "tr" && r.transcript_lang === "hi" ? "hi" : langOf(t.text);
            return (
              <TabsContent key={t.k} value={t.k}
                className="max-h-[60vh] overflow-auto overscroll-contain py-3 font-serif text-[15.5px] leading-[1.65] text-foreground/80 [&:lang(hi)]:leading-[1.8]" lang={lang}>
                {segs.length > 0 ? segs.map((s, i) => {
                  const inner = <><span className={cn("pt-px font-sans text-[12.5px] font-semibold tabular", onSeek ? "text-foreground/70" : "text-subtle-foreground")}>{fmtTime(s.start)}</span><span>{s.text}</span></>;
                  const cls = "-mx-2 grid w-[calc(100%+16px)] grid-cols-[46px_1fr] gap-2.5 rounded-lg px-2 py-1.5 text-left";
                  return onSeek
                    ? <button key={i} type="button" className={cn(cls, "transition-colors hover:bg-muted/60 active:bg-muted")} onClick={() => onSeek(s.start)} aria-label={`Play from ${fmtTime(s.start)}`}>{inner}</button>
                    : <div key={i} className={cls}>{inner}</div>;
                }) : t.k === "body" ? <PagedText text={t.text} /> : <div className="whitespace-pre-wrap">{t.text}</div>}
              </TabsContent>
            );
          })}
        </Tabs>
      </Collapsible.Content>
    </Collapsible.Root>
  );
}
