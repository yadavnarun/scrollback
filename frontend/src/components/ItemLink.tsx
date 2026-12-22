import { useEffect, useRef, type ComponentProps } from "react";
import { Link } from "react-router-dom";
import { api, type ReelCard } from "@/lib/api";
import { createAhead, whenSeen } from "@/lib/ahead";
import { queryClient } from "@/lib/query";

const ahead = createAhead(queryClient, (id) => api.reel(id));

/** A link that opens a save. Its card shows at once on the item page, and the rest is loaded before the tap (lib/ahead.ts). */
export function ItemLink({ r, onPointerDown, ...rest }: { r: ReelCard } & Omit<ComponentProps<typeof Link>, "to" | "state" | "ref">) {
  const ref = useRef<HTMLAnchorElement>(null);
  const { id } = r;
  const ready = r.status === "ready"; // one still being processed changes by the second
  useEffect(() => {
    if (!ready || !ref.current) return;
    return whenSeen(ref.current, () => ahead.want(id), () => ahead.forget(id));
  }, [id, ready]);
  return <Link ref={ref} to={`/reels/${id}`} state={{ card: r }} viewTransition {...rest}
    onPointerDown={(e) => { if (ready) ahead.now(id); onPointerDown?.(e); }} />;
}
