import { ItemRow, List, SectionLabel } from "../../components/kit";
import type { ReelCard } from "../../lib/api";

/** Other saves this one connects to — each row leads with the sentence explaining why (ItemRow's ↔ line). */
export function Connected({ items }: { items: ReelCard[] }) {
  if (!items.length) return null;
  return (
    <section aria-label="Connected">
      <SectionLabel count={items.length}>Connected in your library</SectionLabel>
      <List className="-mt-1">{items.map((x) => <ItemRow key={x.id} r={x} />)}</List>
    </section>
  );
}
