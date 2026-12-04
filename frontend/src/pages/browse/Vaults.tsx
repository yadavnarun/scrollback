/** Browse → Vaults: the libraries you share with other people (personal first), each with its people and counts. */
import { useQueries } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Plus, UsersRound } from "lucide-react";
import { List, SectionLabel } from "@/components/kit";
import { AvatarStack, useMe, VaultDot, vaultCounts } from "@/components/vaults";
import { hasShared, vaultName, vaultsApi } from "@/lib/vaults";
import { ROW, RowEnd } from "./parts";

export function VaultsSection() {
  const me = useMe();
  const vaults = me.data?.vaults ?? [];
  const shared = vaults.filter((v) => v.kind === "shared");
  const details = useQueries({ queries: shared.map((v) => ({ queryKey: ["vault", v.id], queryFn: () => vaultsApi.get(v.id), staleTime: 60_000 })) });
  if (!me.data) return null;
  if (!hasShared(vaults)) {
    return (
      <Link to="/settings/vaults?new=1" className="mt-9 flex min-h-14 items-center gap-3.5 rounded-2xl border border-dashed border-input px-4 py-3 text-left press hover:bg-muted/40">
        <UsersRound className="size-[18px] flex-none text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] font-semibold">Share a vault</span>
          <span className="block text-meta text-muted-foreground">A library you keep with your team, family or study group</span>
        </span>
      </Link>
    );
  }
  return (
    <section aria-labelledby="br-vaults">
      <SectionLabel count={vaults.length} more={{ to: "/settings/vaults", label: "Manage" }}><span id="br-vaults">Vaults</span></SectionLabel>
      <List>
        {vaults.map((v) => {
          const members = details.find((d) => d.data?.id === v.id)?.data?.members;
          return (
            <Link key={v.id} to={`/vaults/${v.id}`} className={ROW}>
              <span className="grid size-10 flex-none place-items-center rounded-[12px] bg-muted"><VaultDot vault={v} className="size-3.5" /></span>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{vaultName(v)}</span>
                <span className="block truncate text-meta text-muted-foreground">{vaultCounts(v)}{v.role && v.kind === "shared" && v.role !== "owner" ? ` · you're ${v.role === "editor" ? "an editor" : "a viewer"}` : ""}</span>
              </span>
              {members && members.length > 1 && <AvatarStack members={members} />}
              <RowEnd />
            </Link>
          );
        })}
        <Link to="/settings/vaults?new=1" className={ROW}>
          <span className="grid size-10 flex-none place-items-center rounded-[12px] shadow-[inset_0_0_0_1px_var(--border)] text-muted-foreground"><Plus className="size-[18px]" /></span>
          <span className="min-w-0 flex-1 text-[15px] font-semibold text-muted-foreground">New shared vault</span>
        </Link>
      </List>
    </section>
  );
}
