import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** The step's headline block: tiny eyebrow, a title, one line of reading copy. */
export function StepHead({ eyebrow, title, children }: { eyebrow: ReactNode; title: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-7">
      <div className="eyebrow mb-2">{eyebrow}</div>
      <h1 className="font-display text-title font-semibold text-balance md:text-[2rem] md:leading-[2.25rem]">{title}</h1>
      {children && <p className="mt-2.5 max-w-[46ch] font-serif text-reading text-muted-foreground text-pretty">{children}</p>}
    </header>
  );
}

/** A numbered instruction block: number on the left, title + body, optional illustration below / beside. */
export function Move({ n, title, children, art, className }: { n: number | ReactNode; title: ReactNode; children?: ReactNode; art?: ReactNode; className?: string }) {
  return (
    <section className={cn("grid grid-cols-[28px_1fr] gap-x-3.5 border-t border-border py-6 first:border-t-0 first:pt-0", className)}>
      <span aria-hidden className="tabular mt-0.5 grid size-7 place-items-center rounded-full border border-foreground/15 font-display text-[13px] font-semibold text-foreground">{n}</span>
      <div className="min-w-0">
        <h2 className="font-display text-heading font-semibold text-balance">{title}</h2>
        {children && <div className="mt-1.5 text-[15px] leading-6 text-muted-foreground text-pretty [&_b]:font-semibold [&_b]:text-foreground [&_p+p]:mt-2">{children}</div>}
        {art && <div className="mt-4">{art}</div>}
      </div>
    </section>
  );
}

// Kbd, CopyField and Aside live in the kit now (`@/components/kit`).
