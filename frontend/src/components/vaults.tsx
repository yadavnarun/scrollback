/**
 * Members & shared vaults: identity (vault dot, avatars), the library scope switcher (phone pill + sheet, desktop rail
 * list), the vault picker used when saving, and the `useMe()` hook. See frontend/DESIGN.md › Vaults.
 */
import { useQueries } from "@tanstack/react-query";
import { Check, ChevronsUpDown, Layers, Plus, Settings2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useApi } from "@/lib/query";
import { setScope, useScope, vaultScope, type ScopeId } from "@/lib/scope";
import { cn } from "@/lib/utils";
import { buzz } from "@/lib/ux";
import {
  editableVaults, hasShared, initials, membersApi, personHue, togglePick, vaultHue, vaultName, vaultsApi,
  type VaultDetail, type VaultMember, type VaultSummary,
} from "@/lib/vaults";
import { Sheet, SheetHeading, useDesktop } from "./kit";
import { Button } from "./ui/button";

/* ============================================================================================
 * Data
 * ========================================================================================== */

/** Who's signed in, their vaults (with role and counts) and their personal vault. Cached as ["me"]. */
export function useMe(enabled = true) {
  return useApi(["me"], () => membersApi.me(), { staleTime: 10_000, enabled });
}

/** One vault with its members, cached as ["vault", id] (the vault page and the switcher share it). */
export const useVault = (id: number, enabled = true) => useApi(["vault", id], () => vaultsApi.get(id), { enabled: enabled && id > 0 });

/** The vault a scope points at (null for "all"). */
export function scopeVault(scope: ScopeId, vaults: VaultSummary[] | undefined): VaultSummary | null {
  if (scope === "all" || !vaults) return null;
  if (scope === "personal") return vaults.find((v) => v.kind === "personal") ?? null;
  const id = Number(scope.slice(6));
  return vaults.find((v) => v.id === id) ?? null;
}

/* ============================================================================================
 * Identity
 * ========================================================================================== */

/** A vault's colour dot: filled in its hue for shared vaults, an ink ring for the personal vault. */
export function VaultDot({ vault, className }: { vault: { id: number; kind: string } | null | undefined; className?: string }) {
  const hue = vaultHue(vault);
  return hue === "ink"
    ? <i aria-hidden className={cn("inline-block size-2.5 flex-none rounded-full border-[1.5px] border-foreground/70", className)} />
    : <i aria-hidden className={cn("inline-block size-2.5 flex-none rounded-full bg-(--tc)", `tc-${hue}`, className)} />;
}

/** A person: initials on a soft tint of their hue. */
export function Avatar({ name, id, size = "md", className, ring }: { name: string; id: number; size?: "sm" | "md" | "lg"; className?: string; ring?: boolean }) {
  return (
    <span aria-hidden title={name}
      className={cn("grid flex-none place-items-center rounded-full bg-[color-mix(in_oklab,var(--tc)_18%,var(--card))] font-sans font-bold text-(--tc-ink) select-none",
        `tc-${personHue(id)}`,
        size === "sm" ? "size-6 text-[10px]" : size === "lg" ? "size-11 text-[15px]" : "size-8 text-[12px]",
        ring && "ring-2 ring-background", className)}>
      {initials(name)}
    </span>
  );
}

/** Overlapping avatars (first `max`), then "+n". Decorative: pair with a text count. */
export function AvatarStack({ members, max = 3, size = "sm", className }: { members: Pick<VaultMember, "user_id" | "name">[]; max?: number; size?: "sm" | "md"; className?: string }) {
  const shown = members.slice(0, max);
  const more = members.length - shown.length;
  return (
    <span aria-hidden className={cn("inline-flex flex-none items-center", className)}>
      {shown.map((m, i) => <Avatar key={m.user_id} name={m.name} id={m.user_id} size={size} ring className={i ? "-ml-1.5" : ""} />)}
      {more > 0 && <span className={cn("-ml-1.5 grid place-items-center rounded-full bg-muted font-bold text-muted-foreground ring-2 ring-background",
        size === "sm" ? "size-6 text-[10px]" : "size-8 text-[11px]")}>+{more}</span>}
    </span>
  );
}

/** "3 people · 12 saves" */
export function vaultCounts(v: Pick<VaultSummary, "member_count" | "item_count" | "kind">): string {
  const saves = `${v.item_count ?? 0} ${(v.item_count ?? 0) === 1 ? "save" : "saves"}`;
  if (v.kind === "personal") return `Only you · ${saves}`;
  const n = v.member_count ?? 1;
  return `${n} ${n === 1 ? "person" : "people"} · ${saves}`;
}

/* ============================================================================================
 * Scope switcher
 * ========================================================================================== */

type ScopeOption = { scope: ScopeId; label: string; sub: string; icon: ReactNode; vault?: VaultSummary };

function scopeOptions(vaults: VaultSummary[]): ScopeOption[] {
  const personal = vaults.find((v) => v.kind === "personal");
  return [
    { scope: "all", label: "Everything", sub: `All ${vaults.length} of your vaults together`, icon: <Layers className="size-[18px]" /> },
    ...(personal ? [{ scope: "personal" as ScopeId, label: "Personal", sub: vaultCounts(personal), icon: <VaultDot vault={personal} className="size-3" />, vault: personal }] : []),
    ...vaults.filter((v) => v.kind === "shared").map((v) => ({
      scope: vaultScope(v.id), label: v.name, sub: vaultCounts(v), icon: <VaultDot vault={v} className="size-3" />, vault: v,
    })),
  ];
}

/** The scope's short label for the pill: "Everything", "Personal", the vault's name. */
export function useScopeLabel(): { scope: ScopeId; label: string; vault: VaultSummary | null; shared: boolean } {
  const scope = useScope();
  const me = useMe();
  const vaults = me.data?.vaults;
  const vault = scopeVault(scope, vaults);
  return { scope, vault, shared: hasShared(vaults), label: scope === "all" ? "Everything" : vault ? vaultName(vault) : "Everything" };
}

/**
 * Phone / tablet: a compact pill in a page header ("● Startup crew ⌄") that opens the scope sheet. Renders nothing
 * until you're in a shared vault (one-person installs never see it). Hidden on desktop, where the rail has the list.
 */
export function ScopeSwitcher({ className }: { className?: string }) {
  const { scope, label, vault, shared } = useScopeLabel();
  const [open, setOpen] = useState(false);
  if (!shared) return null;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} aria-haspopup="dialog" aria-label={`Library: ${label}. Change`}
        className={cn("relative inline-flex h-9 max-w-[min(46vw,220px)] items-center gap-2 rounded-full bg-muted pr-2.5 pl-3 text-sm font-semibold text-foreground press",
          "after:absolute after:-inset-y-1 after:inset-x-0 after:content-[''] hover:bg-secondary xl:hidden", className)}>
        {scope === "all" ? <Layers className="size-4 flex-none text-muted-foreground" /> : <VaultDot vault={vault} />}
        <span className="min-w-0 truncate">{label}</span>
        <ChevronsUpDown className="size-3.5 flex-none text-subtle-foreground" />
      </button>
      {open && <ScopeSheet onClose={() => setOpen(false)} />}
    </>
  );
}

/** The sheet: Everything · Personal · each shared vault (with its people), plus "New vault" / "Manage". */
export function ScopeSheet({ onClose }: { onClose: () => void }) {
  const scope = useScope();
  const me = useMe();
  const nav = useNavigate();
  const vaults = me.data?.vaults ?? [];
  const shared = vaults.filter((v) => v.kind === "shared");
  const { refetch } = me;
  useEffect(() => { refetch(); }, [refetch]); // fresh counts every time it opens
  const details = useQueries({ queries: shared.map((v) => ({ queryKey: ["vault", v.id], queryFn: () => vaultsApi.get(v.id), staleTime: 60_000 })) });
  const members = new Map<number, VaultMember[]>(details.flatMap((d) => (d.data ? [[d.data.id, d.data.members] as const] : [])));
  const pick = (s: ScopeId) => { buzz(6); setScope(s); onClose(); };
  return (
    <Sheet onClose={onClose} label="Which library?">
      <SheetHeading>Which library?</SheetHeading>
      <p className="-mt-1 mb-3 text-sm text-muted-foreground text-pretty">Today, Browse, Search and Ask follow this. Recall and your notes stay yours everywhere.</p>
      <div role="radiogroup" aria-label="Library">
        {scopeOptions(vaults).map((o) => {
          const on = o.scope === scope;
          const people = o.vault ? members.get(o.vault.id) : undefined;
          return (
            <button key={o.scope} type="button" role="radio" aria-checked={on} onClick={() => pick(o.scope)}
              className="flex min-h-[60px] w-full items-center gap-3.5 border-border py-2 text-left press [&+&]:border-t">
              <span className="grid size-9 flex-none place-items-center rounded-xl bg-muted text-muted-foreground">{o.icon}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-display text-[17px] leading-[22px] font-semibold tracking-[-0.012em]">{o.label}</span>
                <span className="block truncate text-meta text-muted-foreground">{o.sub}</span>
              </span>
              {people && people.length > 1 && <AvatarStack members={people} />}
              <span className="grid size-6 flex-none place-items-center">{on && <Check className="size-[18px] text-foreground" strokeWidth={2.4} />}</span>
            </button>
          );
        })}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={() => { onClose(); nav("/settings/vaults?new=1"); }}
          className="relative inline-flex h-9 items-center gap-1.5 rounded-full px-3.5 text-sm font-semibold text-muted-foreground shadow-[inset_0_0_0_1px_var(--border)] press hover:text-foreground after:absolute after:-inset-y-1.5 after:inset-x-0 after:content-['']">
          <Plus className="size-4" />New shared vault
        </button>
        <button type="button" onClick={() => { onClose(); nav("/settings/vaults"); }}
          className="relative inline-flex h-9 items-center gap-1.5 rounded-full px-3.5 text-sm font-semibold text-muted-foreground press hover:text-foreground after:absolute after:-inset-y-1.5 after:inset-x-0 after:content-['']">
          <Settings2 className="size-4" />Manage vaults
        </button>
      </div>
    </Sheet>
  );
}

/** Desktop rail: the libraries as a short radio list under the tabs (only once there's a shared vault). */
export function RailScope() {
  const scope = useScope();
  const me = useMe();
  const vaults = me.data?.vaults ?? [];
  if (!hasShared(vaults)) return null;
  return (
    <div className="mt-7 flex min-h-0 flex-col">
      <div className="mb-1.5 flex items-center px-3">
        <span id="rail-lib" className="eyebrow">Library</span>
        <Link to="/settings/vaults" className="ml-auto -my-2 py-2 text-meta font-semibold text-subtle-foreground hover:text-foreground">Manage</Link>
      </div>
      <div role="radiogroup" aria-labelledby="rail-lib" className="-mx-1 flex min-h-0 flex-col gap-0.5 overflow-y-auto px-1 pb-1">
        {scopeOptions(vaults).map((o) => {
          const on = o.scope === scope;
          return (
            <button key={o.scope} type="button" role="radio" aria-checked={on} onClick={() => setScope(o.scope)}
              className={cn("flex h-10 items-center gap-3 rounded-xl px-3 text-left text-[14.5px] font-semibold press",
                on ? "bg-secondary text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground")}>
              <span className="grid size-5 flex-none place-items-center">{o.scope === "all" ? <Layers className="size-4" /> : o.icon}</span>
              <span className="min-w-0 flex-1 truncate">{o.label}</span>
              {o.vault && <span className="tabular text-meta font-semibold text-subtle-foreground">{o.vault.item_count ?? 0}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** One line under a header while a vault is the scope: what it's for (its context steers summaries and answers). */
export function ScopeNote({ className, what = "Answers" }: { className?: string; what?: string }) {
  const { vault, scope } = useScopeLabel();
  if (scope === "all" || !vault || vault.kind !== "shared") return null;
  return (
    <p className={cn("flex items-start gap-2 text-meta text-muted-foreground", className)}>
      <VaultDot vault={vault} className="mt-[5px] size-2" />
      <span className="min-w-0 text-pretty">
        <span className="font-semibold text-foreground">{vault.name}</span>
        {vault.context ? <> · {what} lean on its context: <span className="line-clamp-2 inline italic">“{vault.context}”</span></> : <> · {vaultCounts(vault)}</>}
      </span>
    </p>
  );
}

/* ============================================================================================
 * Vault picker (saving)
 * ========================================================================================== */

/**
 * "Save to": one chip per vault you can add to (personal first). Multi-select; the last chip can't be turned off.
 * Renders nothing when there's only the personal vault. `value` / `onChange` are vault ids.
 */
export function VaultPicker({ vaults, value, onChange, label = "Save to", className, disabled }: {
  vaults: VaultSummary[] | undefined; value: number[]; onChange: (ids: number[]) => void; label?: string; className?: string; disabled?: boolean;
}) {
  const options = editableVaults(vaults);
  const desktop = useDesktop();
  if (options.length < 2) return null;
  return (
    <div role="group" aria-label={label} className={className}>
      <div className="mb-2 text-meta font-semibold text-muted-foreground">{label}</div>
      <div className={cn("flex gap-2", desktop ? "flex-wrap" : "no-scrollbar -mx-(--gutter) overflow-x-auto px-(--gutter) py-1")}>
        {options.map((v) => {
          const on = value.includes(v.id);
          const last = on && value.length === 1;
          return (
            <button key={v.id} type="button" aria-pressed={on} disabled={disabled}
              title={last ? "A save needs at least one vault" : undefined}
              onClick={() => { const next = togglePick(value, v.id); if (next === value) buzz(4); else { buzz(6); onChange(next); } }}
              className={cn("relative inline-flex h-9 flex-none items-center gap-2 rounded-full pr-3.5 pl-3 text-sm font-semibold whitespace-nowrap press",
                "after:absolute after:-inset-y-1.5 after:inset-x-0 after:content-[''] disabled:opacity-45",
                on ? "bg-foreground text-background" : "bg-muted text-muted-foreground hover:text-foreground")}>
              {on ? <Check className="size-3.5 flex-none" strokeWidth={2.6} /> : <VaultDot vault={v} />}
              {vaultName(v)}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** Where a save lives, as quiet chips ("● Personal  ● Startup crew"). */
export function VaultChips({ vaults, className }: { vaults: { id: number; kind: string; name: string }[]; className?: string }) {
  if (!vaults.length) return null;
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-1.5", className)}>
      {vaults.map((v) => (
        <span key={v.id} className="inline-flex h-7 items-center gap-1.5 rounded-full bg-muted px-2.5 text-[13px] font-semibold text-foreground/85">
          <VaultDot vault={v} className="size-2" />{vaultName(v)}
        </span>
      ))}
    </span>
  );
}

export type { VaultDetail };

/**
 * Empty state for a scope with nothing in it yet (Today, Browse, Search): a shared vault ("Nothing in Startup crew
 * yet" → save something here / invite), or Personal when everything lives in shared vaults.
 */
export function ScopeEmpty({ onAdd, className }: { onAdd?: () => void; className?: string }) {
  const { scope, vault } = useScopeLabel();
  if (scope === "all" || !vault) return null;
  const canSave = atLeastEditor(vault);
  const shared = vault.kind === "shared";
  const ctx = vault.context?.trim();
  return (
    <section className={cn("animate-rise flex flex-col items-start pt-8", className)} aria-labelledby="scope-empty-h">
      <span className="mb-5 grid size-12 place-items-center rounded-2xl bg-muted"><VaultDot vault={vault} className="size-4" /></span>
      <h2 id="scope-empty-h" className="font-display text-title font-semibold text-balance">
        {shared ? `Nothing in ${vault.name} yet` : "Nothing just for you yet"}
      </h2>
      {shared && ctx && <p className="mt-3 max-w-[44ch] border-l-0 font-serif text-[16px] leading-6 text-foreground/80 italic text-pretty">“{ctx}”</p>}
      <p className="mt-2 max-w-[38ch] font-serif text-reading text-muted-foreground text-pretty">
        {!shared ? "Everything you've saved lives in shared vaults. Saves that only you should see go here."
          : canSave ? "Save something here, or add saves you already have from their page — everyone in it sees them."
          : "When the people who edit it add saves, they'll show up here."}
      </p>
      <div className="mt-6 flex flex-wrap gap-2">
        {canSave && onAdd && <Button onClick={onAdd}><Plus />Save something here</Button>}
        {shared && <Button variant="secondary" asChild><Link to={`/vaults/${vault.id}`}>{vault.role === "owner" ? "Invite people" : "About this vault"}</Link></Button>}
        <Button variant="ghost" onClick={() => setScope("all")}><Layers />Show everything</Button>
      </div>
    </section>
  );
}

const atLeastEditor = (v: VaultSummary) => v.role === "owner" || v.role === "editor";
