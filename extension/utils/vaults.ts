/**
 * Pure vault-picker logic (no browser APIs) — unit-tested in vaults.test.ts.
 * Contract: GET /api/me → {ok, user, vaults: [VaultSummary], personal_vault_id, auth} (docs/design/vaults.md).
 * Older servers answer {ok: true} only; then there's no picker and saves carry no `vaults` field.
 */

export type VaultRole = "owner" | "editor" | "viewer";

export type VaultSummary = {
  id: number; name: string; kind: "personal" | "shared"; role: VaultRole;
  item_count?: number; member_count?: number;
};

export type Me = {
  ok: boolean;
  user?: { id: number; name: string; role?: string };
  vaults?: VaultSummary[];
  personal_vault_id?: number;
  auth?: string;
};

/** The vaults the user knows about, when the server supports them; null for an older server. */
export type VaultContext = { userId: number | null; vaults: VaultSummary[]; personalId: number | null };

/** Last-used selection, remembered per server + user so ids never leak across servers or accounts. */
export type LastVaults = { server: string; userId: number | null; ids: number[] };

export function vaultContext(me: Me | null | undefined): VaultContext | null {
  if (!me || !Array.isArray(me.vaults)) return null;
  const personal = me.personal_vault_id ?? me.vaults.find((v) => v.kind === "personal")?.id ?? null;
  return { userId: me.user?.id ?? null, vaults: me.vaults, personalId: personal };
}

export const canAddTo = (v: VaultSummary) => v.role === "owner" || v.role === "editor";

/** What a chip says: the personal vault is always "Personal". */
export const vaultLabel = (v: VaultSummary) => (v.kind === "personal" ? "Personal" : v.name);

/** Vaults the user may add to, personal first, then by name. */
export function editableVaults(ctx: VaultContext | null): VaultSummary[] {
  if (!ctx) return [];
  return ctx.vaults.filter(canAddTo).sort((a, b) =>
    a.kind === b.kind ? a.name.localeCompare(b.name) : a.kind === "personal" ? -1 : 1);
}

/** The picker shows only when there's a choice: more than one vault the user can add to. */
export const showPicker = (ctx: VaultContext | null) => editableVaults(ctx).length > 1;

/**
 * Pre-selected vaults: the last-used set (minus vaults that are gone or no longer editable), else the personal vault.
 * `last` is ignored when it was stored for another server or user.
 */
export function defaultSelection(ctx: VaultContext | null, last: LastVaults | null | undefined, server: string): number[] {
  const editable = editableVaults(ctx);
  if (!editable.length) return [];
  const ids = new Set(editable.map((v) => v.id));
  const sameAccount = last && last.server === server && last.userId === (ctx?.userId ?? null);
  const kept = sameAccount ? [...new Set(last!.ids)].filter((id) => ids.has(id)) : [];
  if (kept.length) return orderLike(editable, kept);
  const personal = ctx?.personalId;
  return [personal != null && ids.has(personal) ? personal : editable[0]!.id];
}

/** Toggle a chip. An empty selection is allowed (the popup then asks for at least one). */
export function toggleVault(selection: number[], id: number, ctx: VaultContext | null): number[] {
  const next = selection.includes(id) ? selection.filter((x) => x !== id) : [...selection, id];
  return orderLike(editableVaults(ctx), next);
}

/**
 * The `vaults` value to send, or undefined to leave the field out (older server, or nothing to choose — the server
 * then uses the personal vault, exactly like before vaults existed).
 */
export function vaultsForRequest(ctx: VaultContext | null, selection: number[]): number[] | undefined {
  if (!showPicker(ctx)) return undefined;
  const ids = new Set(editableVaults(ctx).map((v) => v.id));
  const picked = selection.filter((id) => ids.has(id));
  return picked.length ? picked : undefined;
}

/** Names for the vault ids a save ended up in (unknown ids are skipped), in picker order. */
export function vaultNames(ctx: VaultContext | null, ids: number[] | undefined): string[] {
  if (!ctx || !ids?.length) return [];
  const wanted = new Set(ids);
  return [...ctx.vaults]
    .sort((a, b) => (a.kind === b.kind ? a.name.localeCompare(b.name) : a.kind === "personal" ? -1 : 1))
    .filter((v) => wanted.has(v.id))
    .map(vaultLabel);
}

/** Join names for a sentence: "Personal", "Personal and Startup crew", "A, B and C". */
export function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

function orderLike(order: VaultSummary[], ids: number[]): number[] {
  const set = new Set(ids);
  return order.map((v) => v.id).filter((id) => set.has(id));
}
