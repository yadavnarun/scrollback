/** Item page parts for documents and audio: the file's facts + open/download, the audio player, the outline of a
 *  long document, and body text cut at its `[Page N]` markers. */
import { useEffect, useRef, useState } from "react";
import { Collapsible } from "radix-ui";
import { ArrowUpRight, ChevronDown, Download, ListTree } from "lucide-react";
import { Button } from "../../components/ui/button";
import type { DocumentInfo, OutlinePart } from "../../lib/api";
import { documentFacts, langOf, splitPages } from "../../lib/item";
import type { Seek } from "./Hero";

/** Type, pages, words, author, published, size — one quiet block of hairline-separated facts, then the file itself. */
export function DocumentFacts({ doc }: { doc: DocumentInfo }) {
  const facts = documentFacts(doc);
  if (!facts.length && !doc.url) return null;
  return (
    <section aria-label="About this document" className="mt-6 border-y border-border py-4">
      {facts.length > 0 && (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
          {facts.map((f) => (
            <div key={f.label} className="min-w-0">
              <dt className="text-meta font-medium text-muted-foreground">{f.label}</dt>
              <dd className="truncate text-[15px] font-semibold text-foreground tabular" title={f.value}>{f.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {doc.url && (
        <div className={facts.length ? "mt-4 flex flex-wrap gap-2" : "flex flex-wrap gap-2"}>
          <Button variant="secondary" asChild>
            <a href={doc.url} target="_blank" rel="noreferrer"><ArrowUpRight />Open original</a>
          </Button>
          <Button variant="ghost" asChild>
            <a href={doc.url} download={doc.filename || true}><Download />Download</a>
          </Button>
        </div>
      )}
    </section>
  );
}

/** The episode / recording. Key points and transcript lines with a time seek it (`seek` from the page). */
export function AudioPlayer({ src, seek }: { src: string; seek: Seek }) {
  const el = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    const a = el.current;
    if (!seek || !a) return;
    a.currentTime = seek.t;
    a.play().catch(() => { /* autoplay refused: it's cued at the moment, one tap plays */ });
  }, [seek]);
  return (
    <div id="item-audio" className="mt-5 rounded-2xl bg-muted p-2">
      <audio ref={el} src={src} controls preload="metadata" className="block h-11 w-full" aria-label="Play the recording" />
    </div>
  );
}

/** "What each part covers" for documents summarised in parts — collapsed, like the source drawer. */
export function Outline({ parts }: { parts: OutlinePart[] }) {
  const [open, setOpen] = useState(false);
  if (!parts.length) return null;
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} className="mt-9 border-y border-border">
      <Collapsible.Trigger className="group flex min-h-[60px] w-full items-center gap-3 text-left active:opacity-70">
        <ListTree className="size-[18px] flex-none text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <span className="block font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">Outline</span>
          <span className="block truncate text-meta text-muted-foreground">What each part covers · {parts.length} {parts.length === 1 ? "part" : "parts"}</span>
        </span>
        <ChevronDown className="size-[18px] flex-none text-subtle-foreground transition-transform duration-200 ease-out-quint group-data-[state=open]:rotate-180" />
      </Collapsible.Trigger>
      <Collapsible.Content className="overflow-hidden data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down">
        <ol className="pb-4">
          {parts.map((p, i) => (
            <li key={i} className="grid gap-1 border-t border-border py-3 first:border-t-0 first:pt-1">
              <span className="text-meta font-semibold text-muted-foreground tabular">{p.where}</span>
              <p lang={langOf(p.summary)} className="font-serif text-[15.5px] leading-[1.6] text-foreground text-pretty">{p.summary}</p>
            </li>
          ))}
        </ol>
      </Collapsible.Content>
    </Collapsible.Root>
  );
}

/** Body text with its `[Page N]` marker lines drawn as small page dividers (plain text when it has none). */
export function PagedText({ text }: { text: string }) {
  const parts = splitPages(text);
  if (parts.length <= 1 && parts[0]?.page == null) return <div className="whitespace-pre-wrap">{text}</div>;
  return (
    <>
      {parts.map((p, i) => (
        <div key={i}>
          {p.page != null && (
            <div role="separator" aria-label={`Page ${p.page}`}
              className="my-3 flex items-center gap-3 font-sans text-[11px] font-semibold tracking-[0.06em] text-subtle-foreground uppercase tabular before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">
              Page {p.page}
            </div>
          )}
          <div className="whitespace-pre-wrap">{p.text}</div>
        </div>
      ))}
    </>
  );
}
