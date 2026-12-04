import type { ReactNode } from "react";
import { useScopeLabel, VaultDot, vaultCounts } from "@/components/vaults";
import { Mark, topicHue, Wordmark } from "@/components/kit";
import { cn } from "@/lib/utils";

/** Step 1 — the brand moment and three promises, each shown with a tiny example of the real thing. */
export function Intro({ joined = false }: { joined?: boolean }) {
  const { vault } = useScopeLabel();
  return (
    <div>
      {joined && vault?.kind === "shared" && (
        <div role="status" className="mb-2 flex items-center gap-3 rounded-2xl bg-muted/70 px-4 py-3.5">
          <span className="grid size-9 flex-none place-items-center rounded-xl bg-card"><VaultDot vault={vault} className="size-3" /></span>
          <span className="min-w-0">
            <span className="block text-[15px] font-semibold">You're in {vault.name}</span>
            <span className="block text-meta text-muted-foreground">{vaultCounts(vault)} — already in your library. Here's how Scrollback works.</span>
          </span>
        </div>
      )}
      <div className="flex flex-col items-start pt-2 pb-8 md:pt-6">
        <Mark className="size-16 rounded-[18px] shadow-card md:size-20 md:rounded-[22px]" />
        <h1 className="mt-5"><Wordmark className="text-[3rem] md:text-[3.75rem]" /><span className="sr-only"> — welcome</span></h1>
        <p className="mt-3 max-w-[30ch] font-serif text-[1.25rem] leading-[1.6rem] text-foreground text-pretty md:text-[1.375rem] md:leading-8">
          Everything you saved from your feeds, finally <em>useful</em>.
        </p>
      </div>

      <ol className="border-t border-border">
        <Promise n="01" title="Share it, it gets understood"
          body="Reels, videos, threads, articles, screenshots. Each one is watched or read, summarised and filed by topic."
          example={<>
            <span className="flex items-center gap-2 text-meta font-medium text-muted-foreground">
              <span className="tc-orchid size-1.5 rounded-full bg-(--tc)" />Reel · @hookdoctor.edits
            </span>
            <span className="mt-1 block font-serif text-[15px] leading-[22px] text-foreground">Open on the payoff, then rewind: the 3‑beat hook that keeps people past second two.</span>
          </>} />
        <Promise n="02" title="Find it by what it said"
          body="Search for the idea, not the caption. Or ask a question and get an answer built from your own saves."
          example={<>
            <span className="flex h-9 items-center gap-2 rounded-lg bg-muted px-3 text-[14px] text-foreground">
              that j-cut trick<span className="ml-px h-4 w-px animate-pulse bg-foreground" />
            </span>
            <span className="mt-2 flex items-center gap-2 text-meta text-muted-foreground">
              <span className={cn(`tc-${topicHue("Video Editing")}`, "size-1.5 rounded-full bg-(--tc)")} />Video Editing · found in a reel from March
            </span>
          </>} />
        <Promise n="03" title="Keep the good parts"
          body="Star the points worth keeping. A one-minute Recall brings them back right before you'd forget."
          example={<>
            <span className="block font-serif text-[15px] leading-[22px] text-foreground">
              <mark className="marker rounded-[3px] px-0.5 text-inherit">Cut on the motion, not after it.</mark>
            </span>
            <span className="mt-1.5 block text-meta text-muted-foreground">Back in Recall on Thursday</span>
          </>} />
      </ol>
    </div>
  );
}

function Promise({ n, title, body, example }: { n: string; title: string; body: string; example: ReactNode }) {
  return (
    <li className={cn("grid gap-x-5 gap-y-3 border-b border-border py-5 md:grid-cols-[1fr_260px] md:py-6")}>
      <div className="grid grid-cols-[30px_1fr] gap-x-2">
        <span className="tabular pt-[3px] font-display text-[13px] font-semibold text-subtle-foreground">{n}</span>
        <div>
          <h2 className="font-display text-heading font-semibold">{title}</h2>
          <p className="mt-1 text-[15px] leading-[22px] text-muted-foreground text-pretty">{body}</p>
        </div>
      </div>
      <div aria-hidden className="ml-[38px] rounded-xl border border-dashed border-foreground/15 p-3 md:ml-0 md:self-start">{example}</div>
    </li>
  );
}
