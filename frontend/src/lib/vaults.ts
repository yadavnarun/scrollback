/**
 * Members and shared vaults: types, the API (docs/design/vaults.md › API reference) and the pure helpers the vault
 * screens share (roles, colours, initials, the vault picker's default, token display).
 */
import { req } from "./api";
import { parseScope, scopeVaultId, type ScopeId } from "./scope";

export type VaultRole = "owner" | "editor" | "viewer";
export type User = { id: number; name: string; email: string | null; role: "owner" | "member"; created_at: string | null; disabled: boolean };
export type VaultSummary = {
  id: number; name: string; kind: "personal" | "shared"; context: string | null; role: VaultRole | null;
  created_by: number | null; created_at: string | null; item_count: number | null; member_count: number | null;
};
export type VaultMember = { user_id: number; name: string; role: VaultRole; joined_at: string };
export type VaultDetail = VaultSummary & { members: VaultMember[] };
/** A vault holding an item, as the item page sees it (`note` is the vault-wide "why we saved this"). */
export type VaultRef = { id: number; name: string; kind: "personal" | "shared"; role: VaultRole | null; note: string | null; added_at: string | null };
export type Me = {
  ok: boolean; user: User; vaults: VaultSummary[]; personal_vault_id: number;
  auth: "session" | "token" | "app_token" | null; session_id: number | null;
};
export type DeviceSession = { id: number; label: string | null; created_at: string | null; last_used_at: string | null; current: boolean };
export type ApiToken = { id: number; name: string; prefix: string; created_at: string | null; last_used_at: string | null };
export type Invite = {
  id: number; kind: "member" | "device"; vault_id: number | null; vault_name: string | null; role: VaultRole | null;
  name: string | null; created_by: number | null; created_at: string | null; expires_at: string | null;
  used_at: string | null; used_by: number | null; status: "active" | "used" | "expired" | "revoked";
  token?: string; path?: string;
};
export type InvitePreview = { kind: "member" | "device"; inviter: string | null; vault_name: string | null; role: VaultRole | null; name: string | null; expires_at: string | null };
export type AdminUser = User & { sessions: number; tokens: number; vaults: number };

const json = (b: unknown) => JSON.stringify(b);

export const membersApi = {
  me: () => req<Me>("/api/me"),
  rename: (name: string) => req<User>("/api/me", { method: "PATCH", body: json({ name }) }),
  sessions: () => req<DeviceSession[]>("/api/me/sessions"),
  revokeSession: (id: number) => req<void>(`/api/me/sessions/${id}`, { method: "DELETE" }),
  tokens: () => req<ApiToken[]>("/api/me/tokens"),
  createToken: (name: string) => req<ApiToken & { token: string }>("/api/me/tokens", { method: "POST", body: json({ name }) }),
  revokeToken: (id: number) => req<void>(`/api/me/tokens/${id}`, { method: "DELETE" }),
  deviceLink: () => req<Invite>("/api/me/device-link", { method: "POST" }),
  invites: () => req<Invite[]>("/api/invites"),
  invite: (body: { vault_id?: number | null; role?: VaultRole; name?: string | null; expires_hours?: number }) =>
    req<Invite>("/api/invites", { method: "POST", body: json(body) }),
  revokeInvite: (id: number) => req<void>(`/api/invites/${id}`, { method: "DELETE" }),
  /** No auth: what a /join link is for. 404 when it's used up or expired. */
  preview: (token: string) => req<InvitePreview>(`/api/invites/preview?token=${encodeURIComponent(token)}`, {}, { authRedirect: false }),
  redeem: (token: string, name?: string, device_name?: string) =>
    req<{ ok: boolean; user: User; vault_id: number | null; joined_existing: boolean }>("/api/invites/redeem",
      { method: "POST", body: json({ token, name: name || null, device_name: device_name || null }) }, { authRedirect: false }),
  /** Who am I, without bouncing to /login when signed out (null then). */
  whoami: () => req<Me>("/api/me", {}, { authRedirect: false }).catch(() => null),
  users: () => req<{ id: number; name: string; role: string }[]>("/api/users"),
  adminUsers: () => req<AdminUser[]>("/api/admin/users"),
  adminPatch: (id: number, body: { name?: string; disabled?: boolean }) => req<User>(`/api/admin/users/${id}`, { method: "PATCH", body: json(body) }),
  adminSignOut: (id: number) => req<void>(`/api/admin/users/${id}/sessions`, { method: "DELETE" }),
};

export const vaultsApi = {
  list: () => req<VaultSummary[]>("/api/vaults"),
  create: (name: string, context?: string | null) => req<VaultDetail>("/api/vaults", { method: "POST", body: json({ name, context: context || null }) }),
  get: (id: number) => req<VaultDetail>(`/api/vaults/${id}`),
  patch: (id: number, body: { name?: string; context?: string }) => req<VaultDetail>(`/api/vaults/${id}`, { method: "PATCH", body: json(body) }),
  remove: (id: number) => req<void>(`/api/vaults/${id}`, { method: "DELETE" }),
  addMember: (id: number, user_id: number, role: VaultRole) => req<VaultDetail>(`/api/vaults/${id}/members`, { method: "POST", body: json({ user_id, role }) }),
  setRole: (id: number, user_id: number, role: VaultRole) => req<VaultDetail>(`/api/vaults/${id}/members/${user_id}`, { method: "PATCH", body: json({ role }) }),
  removeMember: (id: number, user_id: number) => req<void>(`/api/vaults/${id}/members/${user_id}`, { method: "DELETE" }),
  setItemNote: (id: number, reelId: number, note: string) =>
    req<{ vault_id: number; reel_id: number; note: string | null }>(`/api/vaults/${id}/items/${reelId}`, { method: "PATCH", body: json({ note }) }),
  setReelVaults: (reelId: number, vault_ids: number[]) =>
    req<{ deleted: boolean; vaults: VaultRef[] }>(`/api/reels/${reelId}/vaults`, { method: "PUT", body: json({ vault_ids }) }),
};

/* ---------------------------------------------------------------------------------------------
 * Roles
 * ------------------------------------------------------------------------------------------- */

const RANK: Record<VaultRole, number> = { viewer: 0, editor: 1, owner: 2 };
export const atLeast = (role: VaultRole | null | undefined, needed: VaultRole) => !!role && RANK[role] >= RANK[needed];
export const canAdd = (v: { role: VaultRole | null }) => atLeast(v.role, "editor");

export const ROLE_LABEL: Record<VaultRole, string> = { owner: "Owner", editor: "Editor", viewer: "Viewer" };
export const ROLE_BLURB: Record<VaultRole, string> = {
  owner: "Everything, plus inviting people and deleting the vault",
  editor: "Adds and removes saves, edits the context",
  viewer: "Reads, searches and asks — can't change anything",
};

/** Vaults you can save into (owner or editor), personal first. */
export function editableVaults<T extends { role: VaultRole | null; kind: string }>(vaults: T[] | null | undefined): T[] {
  return (vaults ?? []).filter(canAdd).sort((a, b) => Number(b.kind === "personal") - Number(a.kind === "personal"));
}

export const hasShared = (vaults: { kind: string }[] | null | undefined) => !!vaults?.some((v) => v.kind === "shared");

/** "Personal" for the personal vault (whatever it's called), else the vault's name. */
export const vaultName = (v: { kind: string; name: string }) => (v.kind === "personal" ? "Personal" : v.name);

/* ---------------------------------------------------------------------------------------------
 * Identity: colour + initials
 * ------------------------------------------------------------------------------------------- */

/** Vault hues: a small fixed set, picked by id, so every member sees the same colour for the same vault. The personal
 *  vault is ink (no hue). Coral is the brand, marker yellow means "remembered" and tangerine is the warning dot, so
 *  none of those is used. */
export const VAULT_HUES = ["iris", "cyan", "rose", "lime", "sky", "orchid", "mint"] as const;
export type VaultHue = (typeof VAULT_HUES)[number] | "ink";
export function vaultHue(v: { id: number; kind: string } | null | undefined): VaultHue {
  if (!v || v.kind === "personal") return "ink";
  return VAULT_HUES[(v.id - 1 + VAULT_HUES.length * 1000) % VAULT_HUES.length];
}

/** A stable small number from a name, for an avatar when there's no user id (an invite's "from"). */
export function nameId(name: string): number {
  let h = 7;
  for (const ch of name) h = (h * 31 + ch.codePointAt(0)!) % 9973;
  return h + 1;
}

/** People get a hue from the same set by user id (avatars in member stacks). */
export const personHue = (userId: number) => VAULT_HUES[(userId * 3 + 1) % VAULT_HUES.length];

/** "Sam Lee" → "SL", "sam" → "S", "  " → "?" */
export function initials(name: string | null | undefined): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  const first = [...parts[0]][0] ?? "";
  const last = parts.length > 1 ? [...parts[parts.length - 1]][0] ?? "" : "";
  return (first + last).toUpperCase();
}

/* ---------------------------------------------------------------------------------------------
 * The vault picker (Save sheet, share page, onboarding, extension)
 * ------------------------------------------------------------------------------------------- */

export const LAST_VAULTS_KEY = "scrollback.save-vaults.v1";

export function loadLastVaults(): number[] | null {
  try {
    const v = JSON.parse(localStorage.getItem(LAST_VAULTS_KEY) || "null");
    return Array.isArray(v) ? v.filter((x) => Number.isInteger(x)) : null;
  } catch { return null; }
}
export function rememberVaults(ids: number[]): void {
  try { localStorage.setItem(LAST_VAULTS_KEY, JSON.stringify([...new Set(ids)])); } catch { /* private mode */ }
}

/**
 * Which vaults a new save goes to by default:
 * 1. looking at a shared vault you can add to (the scope) → that vault;
 * 2. else the last set you saved into, minus vaults you've left or can only view;
 * 3. else your personal vault.
 */
export function defaultVaults(vaults: VaultSummary[] | null | undefined, opts: { last?: number[] | null; scope?: ScopeId; personalId?: number | null } = {}): number[] {
  const editable = editableVaults(vaults);
  const ok = new Set(editable.map((v) => v.id));
  const personal = opts.personalId ?? editable.find((v) => v.kind === "personal")?.id ?? null;
  const scoped = opts.scope ? scopeVaultId(parseScope(opts.scope), personal) : null;
  if (scoped != null && ok.has(scoped) && opts.scope !== "personal") return [scoped];
  const last = (opts.last ?? []).filter((id) => ok.has(id));
  if (last.length) return [...new Set(last)];
  return personal != null ? [personal] : editable.slice(0, 1).map((v) => v.id);
}

/** Toggle a vault in the picked set; the set never goes empty (the last chip stays on). */
export function togglePick(picked: number[], id: number): number[] {
  if (picked.includes(id)) return picked.length > 1 ? picked.filter((x) => x !== id) : picked;
  return [...picked, id];
}

/** "Personal", "Personal and Startup crew", "Personal, Startup crew and Family" */
export function listNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** The toast after a save: where it went, in a few words. Quiet ("Saved") when it went only to Personal. */
export function savedToMessage(ids: number[], vaults: { id: number; kind: string; name: string }[] | null | undefined,
  r: { duplicate?: boolean; added_to?: number[] | null }): string {
  const name = (id: number) => { const v = vaults?.find((x) => x.id === id); return v ? vaultName(v) : null; };
  const names = ids.map(name).filter((n): n is string => !!n);
  const added = (r.added_to ?? []).map(name).filter((n): n is string => !!n);
  if (r.duplicate) return added.length ? `Already in your library — added to ${listNames(added)}` : "Already in your library — here it is";
  if (!names.length || (names.length === 1 && names[0] === "Personal")) return "Saved";
  return `Saved to ${listNames(names)}`;
}

/* ---------------------------------------------------------------------------------------------
 * Links and tokens
 * ------------------------------------------------------------------------------------------- */

/** The full invite / device link for a `path` from the API ("/join/<token>"). */
export const joinUrl = (path: string, origin = typeof location !== "undefined" ? location.origin : "") => `${origin}${path}`;

/** The token in a pasted /join link (or a bare token), else null. */
export function joinToken(text: string): string | null {
  const m = /\/join\/([A-Za-z0-9_-]{16,})/.exec(text.trim());
  return m ? m[1] : null;
}

/** A personal access token as shown after it was created: whole, but readable ("sbp_AbCd…"). For lists only the
 *  stored prefix exists: "sbp_AbCdEf••••". */
export const PAT_PREFIX = "sbp_";
export const isPersonalToken = (t: string) => t.trim().startsWith(PAT_PREFIX);
export const maskedToken = (prefix: string) => `${prefix}${"•".repeat(4)}`;

/** "in 14 min", "in 3 days", "expired" — for invite and device links. */
export function expiresIn(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return "expired";
  const min = Math.round(ms / 60_000);
  if (min < 60) return `in ${Math.max(1, min)} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `in ${h} hour${h === 1 ? "" : "s"}`;
  const d = Math.round(h / 24);
  return `in ${d} days`;
}

/** A device label for sessions ("Chrome on Mac"), from the user agent. */
export function deviceName(ua = typeof navigator !== "undefined" ? navigator.userAgent : ""): string {
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /CriOS|Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android" : /Mac OS X|Macintosh/.test(ua) ? "Mac"
    : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} on ${os}` : browser;
}

/** How a conversation's scope reads in Ask history. */
export function scopeName(scope: string | null | undefined, vaults: { id: number; kind: string; name: string }[] | null | undefined): string {
  const s = parseScope(scope);
  if (s === "all") return "Everything";
  if (s === "personal") return "Personal";
  const v = vaults?.find((x) => x.id === scopeVaultId(s));
  return v ? vaultName(v) : "A vault you left";
}
