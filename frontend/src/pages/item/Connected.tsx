import { lazy, Suspense } from "react";
import { ItemRow, List, SectionLabel } from "../../components/kit";
import type { ReelCard } from "../../lib/api";

const MiniGraph = lazy(() => import("../../components/MiniGraph"));

const KIND: Record<string, string> = {
  same_idea: "Same idea", example_of: "An example", builds_on: "Builds on it", contradicts: "Disagrees",
  same_subject: "Same subject",
};

/** Other saves this one connects to — each row leads with the sentence explaining why (ItemRow's ↔ line) and says
 * what kind of connection it is; above them, the neighbourhood as a small graph. */
export function Connected({ items, reelId }: { items: ReelCard[]; reelId?: number }) {
  if (!items.length) return null;
  return (
    <section aria-label="Connected">
      <SectionLabel count={items.length} more={reelId ? { to: `/graph?focus=reel:${reelId}`, label: "Graph" } : undefined}>Connected in your library</SectionLabel>
      {reelId && <Suspense fallback={null}><MiniGraph focus={`reel:${reelId}`} /></Suspense>}
      <List className="-mt-1">
        {items.map((x) => (
          <ItemRow key={x.id} r={x.link_kind && KIND[x.link_kind] && x.link_reason ? { ...x, link_reason: `${KIND[x.link_kind]} — ${x.link_reason}` } : x} />
        ))}
      </List>
    </section>
  );
}
