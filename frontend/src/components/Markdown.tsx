import { type ComponentProps, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Citation } from "../lib/api";
import { langOf } from "../lib/item";
import { freshStart, hideOpenBold, remarkCitations } from "../lib/markdown";
import { cn } from "../lib/utils";

type Props = {
  text: string; citations: Citation[]; onCite: (c: Citation) => void; variant?: "reading"; className?: string;
  /** streaming: absolute offsets where each streamed chunk began; the newest chunks fade in */
  bounds?: number[];
};

/**
 * Claude-written Markdown (react-markdown + GFM) with tappable [n] citations, set in Literata (`.md` in app.css).
 * A citation is glued to the word before it so it never starts a line on its own.
 * variant="reading": long-form (topic "What you know", digests) — serif heads, hairline-dash lists.
 */
export function Markdown({ text, citations, onCite, variant, className, bounds }: Props) {
  const byN = new Map(citations.map((c) => [c.n, c]));
  const reading = variant === "reading";

  const head = ({ children }: { children?: ReactNode }) => reading
    ? <h2 className="mt-8 mb-2 font-serif text-[1.3125rem] leading-7 font-semibold tracking-[-0.012em] text-foreground">{children}</h2>
    : <h4 className="mt-6 mb-1.5 font-display text-heading font-semibold">{children}</h4>;

  const components = {
    h1: head, h2: head, h3: head, h4: head, h5: head, h6: head,
    button: ({ node: _n, children, ...p }: ComponentProps<"button"> & { node?: unknown; "data-cite"?: string | number }) => {
      const n = Number(p["data-cite"]);
      const c = byN.get(n);
      if (!c) return <>[{children}]</>;
      return <button type="button" className="cite" onClick={() => onCite(c)} aria-label={`Source ${n}: ${c.title}`}>{n}</button>;
    },
    "x-chunk": ({ node: _n, className: cls, children }: { node?: unknown; className?: string; children?: ReactNode }) =>
      <span className={cls}>{children}</span>,
    a: ({ node: _n, href, children }: ComponentProps<"a"> & { node?: unknown }) => (
      <a href={href} target={href?.startsWith("http") ? "_blank" : undefined} rel="noopener noreferrer"
        className="text-foreground underline decoration-border decoration-1 underline-offset-[3px] hover:decoration-foreground">{children}</a>
    ),
    blockquote: ({ children }: { children?: ReactNode }) => <blockquote className="my-4 border-l border-border pl-4 text-muted-foreground italic">{children}</blockquote>,
    code: ({ children }: { children?: ReactNode }) => <code className="rounded-[5px] bg-muted px-1 py-px font-mono text-[0.86em]">{children}</code>,
    pre: ({ children }: { children?: ReactNode }) => <pre className="my-4 overflow-x-auto rounded-xl bg-muted p-3.5 text-sm leading-6 [&_code]:bg-transparent [&_code]:p-0">{children}</pre>,
    hr: () => <hr className="my-7 border-border" />,
    table: ({ children }: { children?: ReactNode }) => (
      <div className="no-scrollbar my-4 overflow-x-auto"><table className="w-full border-collapse font-sans text-sm">{children}</table></div>
    ),
    th: ({ children }: { children?: ReactNode }) => <th className="border-b border-border py-2 pr-4 text-left font-semibold">{children}</th>,
    td: ({ children }: { children?: ReactNode }) => <td className="border-b border-border py-2 pr-4 align-top">{children}</td>,
    img: () => null,
  } as unknown as Components;

  return (
    <div className={cn("md", reading && "md-reading", bounds && "streaming", className)} lang={langOf(text)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, [remarkCitations, bounds ? { bounds, freshFrom: freshStart(bounds) } : {}]]}
        components={components}>
        {bounds ? hideOpenBold(text) : text}
      </ReactMarkdown>
    </div>
  );
}
