import { useState } from "react";
import { Link } from "react-router-dom";
import { Accordion } from "radix-ui";
import { ChevronDown, Sparkles } from "lucide-react";
import { SectionLabel } from "../../components/kit";
import { chipVariants } from "../../components/kit";
import { cn } from "../../lib/utils";
import { TimeChip, TimeLabel } from "./KeyPoints";

export type Craft = {
  how_its_made: string; pacing: string; difficulty: string; style_tags: string[]; cuts_per_min?: number;
  techniques: { name: string; category: string; start_s: number; evidence: string; confidence: string; how_to: string }[];
};

const ORDER: Record<string, number> = { high: 0, medium: 1, low: 2 };
const CONF: Record<string, { label: string; cls: string }> = {
  high: { label: "Clearly seen", cls: "bg-success/12 text-success" },
  medium: { label: "Likely", cls: "bg-muted text-foreground/75" },
  low: { label: "Possibly", cls: "text-muted-foreground shadow-[inset_0_0_0_1px_var(--border)]" },
};

/** "How it's made": the editing / VFX craft of a video, with how to recreate each technique. */
export function HowMade({ craft, onSeek, sourceUrl }: { craft: Craft; onSeek?: (t: number) => void; sourceUrl?: string | null }) {
  const [full, setFull] = useState(false);
  const long = craft.how_its_made.length > 320;
  const techniques = [...craft.techniques].sort((a, b) => (ORDER[a.confidence] ?? 3) - (ORDER[b.confidence] ?? 3));
  const facts = [
    craft.difficulty && `${craft.difficulty[0].toUpperCase()}${craft.difficulty.slice(1)} to recreate`,
    craft.cuts_per_min ? `~${Math.round(craft.cuts_per_min)} cuts a minute` : null,
  ].filter(Boolean) as string[];

  return (
    <section aria-label="How it's made">
      <SectionLabel>How it's made</SectionLabel>
      {facts.length > 0 && (
        <div className="-mt-1 mb-3 flex flex-wrap gap-1.5">
          {facts.map((f) => <span key={f} className="inline-flex h-6 items-center rounded-md bg-muted px-2 text-[12.5px] font-semibold text-foreground/75">{f}</span>)}
        </div>
      )}
      <p className={cn("font-serif text-reading text-pretty", long && !full && "line-clamp-5")}>{craft.how_its_made}</p>
      {long && (
        <button type="button" onClick={() => setFull(!full)} aria-expanded={full}
          className="relative mt-1 text-sm font-semibold text-muted-foreground after:absolute after:-inset-3 after:content-[''] hover:text-foreground">
          {full ? "Show less" : "Read more"}
        </button>
      )}

      {craft.style_tags.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {craft.style_tags.map((t) => (
            <Link key={t} to={`/list?technique=${encodeURIComponent(t)}`} className={cn(chipVariants({ tone: "ghost", size: "sm" }), "text-foreground")}>
              <Sparkles className="size-3.5! text-muted-foreground" />{t}
            </Link>
          ))}
        </div>
      )}

      {techniques.length > 0 && (
        <>
          <div className="eyebrow mt-6 mb-1">Techniques · tap to recreate</div>
          <Accordion.Root type="single" collapsible className="border-b border-border">
            {techniques.map((t, i) => {
              const conf = CONF[t.confidence] ?? CONF.medium;
              return (
                <Accordion.Item key={i} value={String(i)} className="border-t border-border">
                  <Accordion.Header>
                    <Accordion.Trigger className="group flex min-h-[54px] w-full items-center gap-3 py-2.5 text-left transition-colors hover:text-foreground active:bg-muted/60">
                      <span className="min-w-0 flex-1 font-display text-base leading-[21px] font-semibold tracking-[-0.01em]">{t.name}</span>
                      <span className={cn("inline-flex h-[22px] items-center rounded-full px-2 text-[11.5px] font-bold tracking-[0.02em]", conf.cls)}
                        title={`Confidence: ${conf.label.toLowerCase()}`}>{conf.label}</span>
                      <ChevronDown className="size-4 flex-none text-subtle-foreground transition-transform duration-200 ease-out-quint group-data-[state=open]:rotate-180" />
                    </Accordion.Trigger>
                  </Accordion.Header>
                  <Accordion.Content className="overflow-hidden data-[state=closed]:animate-accordion-up data-[state=open]:animate-accordion-down">
                    <div className="pb-4">
                      {t.evidence && (
                        <p className="text-sm leading-[21px] text-muted-foreground">
                          {t.start_s >= 0 && (onSeek ? <TimeChip t={t.start_s} onSeek={onSeek} className="mr-2 align-[1px]" />
                            : <TimeLabel t={t.start_s} sourceUrl={sourceUrl} className="mr-2 align-[1px]" />)}
                          {t.evidence}
                        </p>
                      )}
                      {t.how_to && (
                        <div className="mt-3 rounded-xl bg-muted/70 px-3.5 py-3">
                          <div className="eyebrow">Recreate it</div>
                          <p className="mt-1 font-serif text-base leading-[25px] text-pretty">{t.how_to}</p>
                        </div>
                      )}
                    </div>
                  </Accordion.Content>
                </Accordion.Item>
              );
            })}
          </Accordion.Root>
        </>
      )}

      {craft.pacing && (
        <div className="mt-5">
          <div className="eyebrow mb-1">Pacing</div>
          <p className="font-serif text-base leading-[25px] text-foreground/80 text-pretty">{craft.pacing}</p>
        </div>
      )}
    </section>
  );
}
