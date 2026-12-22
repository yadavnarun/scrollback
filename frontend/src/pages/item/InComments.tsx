import type { ReactNode } from "react";
import { SectionLabel } from "../../components/kit";

export type Audience = { reaction?: string; draws?: string[]; how_made?: string; doubts?: string[] };

/** features.audience when it says something (it's untyped JSON from the backend). */
export function audienceOf(features: Record<string, unknown> | null | undefined): Audience | null {
  const a = features?.audience as Audience | undefined;
  return a && (a.reaction || a.how_made || a.draws?.length || a.doubts?.length) ? a : null;
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return <div className="mt-5"><h3 className="eyebrow mb-1.5">{title}</h3>{children}</div>;
}

const Points = ({ items }: { items: string[] }) => (
  <ul className="list-disc space-y-1.5 pl-5 text-[15px] leading-[23px] text-pretty marker:text-muted-foreground">
    {items.map((t) => <li key={t}>{t}</li>)}
  </ul>
);

/** "In the comments": how people reacted, what draws them in, what was said about how it was made, and what they doubt. */
export function InComments({ audience: a }: { audience: Audience }) {
  return (
    <section aria-label="In the comments">
      <SectionLabel>In the comments</SectionLabel>
      {a.reaction && <p className="font-serif text-reading text-pretty">{a.reaction}</p>}
      {!!a.draws?.length && <Part title="What draws people in"><Points items={a.draws} /></Part>}
      {a.how_made && <Part title="Said about how it was made"><p className="text-[15px] leading-[23px] text-pretty">{a.how_made}</p></Part>}
      {!!a.doubts?.length && <Part title="Doubts and open questions"><Points items={a.doubts} /></Part>}
    </section>
  );
}
