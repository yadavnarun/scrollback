/**
 * Minimal Scrollback API client. Auth is a personal access token (`sbp_…`, Settings → Account) or the owner's access
 * code (APP_TOKEN), sent as a bearer token; cookies are never sent. No browser APIs: usable from Node with any `fetch`.
 * Contract: backend/app/auth.py (Bearer), backend/app/api/reels.py (POST /api/reels, POST /api/reels/upload),
 * backend/app/api/members.py (GET /api/me), docs/design/vaults.md.
 */
import { normalizeToken } from "./token";
import { creatorUrl, itemUrl } from "./url";
import type { Me } from "./vaults";

export type Settings = { server: string; token: string };

export type ErrorCode = "not_configured" | "no_permission" | "unreachable" | "unauthorized" | "rejected" | "server";

export class ScrollbackError extends Error {
  /**
   * `status`: the HTTP status, when there was a response. `fromServer`: the error body was Scrollback's own JSON
   * (`{detail}`), as opposed to a proxy/tunnel error page — e.g. a 403 from Scrollback is about the item (a vault you
   * can only view), a bare 403 from a proxy in front of it is about access.
   */
  constructor(public code: ErrorCode, message: string, public status?: number, public fromServer = false) {
    super(message);
    this.name = "ScrollbackError";
  }
}

/**
 * What the server said, in the shape the UI needs. `openUrl` is where "Open in Scrollback" goes.
 * "duplicate" means *you* could already see it; sharing something another member saved earlier is a "saved" (and may
 * come back already `ready`). `vaultIds`: every vault of yours that now holds it; `addedTo`: the ones this save added
 * it to. Both are empty on servers without vaults.
 */
export type SaveResult =
  | { kind: "saved" | "duplicate"; id: number; status: string; openUrl: string; vaultIds: number[]; addedTo: number[] }
  | { kind: "following"; handle: string; platform: string; already: boolean; openUrl: string };

type ShareResponse = {
  id?: number; status: string; duplicate: boolean;
  vault_ids?: number[]; added_to?: number[];
  followed_creator?: { id: number; handle: string; platform: string };
};

export type SaveOptions = { note?: string; vaults?: (number | string)[] };

/** JSON body for POST /api/reels. Empty note and empty/absent `vaults` are left out (the server defaults to Personal). */
export function shareBody(text: string, { note, vaults }: SaveOptions = {}) {
  const body: { text: string; note?: string; vaults?: (number | string)[] } = { text };
  if (note?.trim()) body.note = note.trim();
  if (vaults?.length) body.vaults = [...vaults];
  return body;
}

/** Multipart body for POST /api/reels/upload: `file`, optional `note`, `vaults` repeated once per vault. */
export function uploadForm(blob: Blob, filename: string, { note, vaults }: SaveOptions = {}) {
  const fd = new FormData();
  fd.append("file", blob, filename);
  if (note?.trim()) fd.append("note", note.trim());
  for (const v of vaults ?? []) fd.append("vaults", String(v));
  return fd;
}

export const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif", "image/heic", "image/heif"];

export type ClientOptions = {
  /** Give up after this long (no response = "unreachable"; a sleeping tunnel can hang instead of failing). */
  timeoutMs?: number;
};

export function createClient(settings: Settings, fetchImpl: typeof fetch = (...a) => fetch(...a), opts: ClientOptions = {}) {
  const server = settings.server?.replace(/\/+$/, "");
  const token = normalizeToken(settings.token ?? "");
  if (!server || !token) throw new ScrollbackError("not_configured", "Connect Scrollback first.");

  async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${token}`);
    headers.set("Accept", "application/json");
    if (typeof init.body === "string") headers.set("Content-Type", "application/json");
    let r: Response;
    const signal = opts.timeoutMs ? AbortSignal.timeout(opts.timeoutMs) : undefined;
    try {
      r = await fetchImpl(`${server}${path}`, { ...init, headers, credentials: "omit", signal });
    } catch {
      const host = new URL(server).host;
      throw new ScrollbackError("unreachable", signal?.aborted
        ? `${host} didn't answer in time. Is Scrollback running?` : `Can't reach ${host}. Is Scrollback running?`);
    }
    if (r.status === 401) throw new ScrollbackError("unauthorized", "Scrollback didn't accept the access token.", 401);
    if (!r.ok) {
      let detail = "";
      try {
        const b = await r.json();
        detail = typeof b.detail === "string" ? b.detail : "";
      } catch { /* not JSON — e.g. a proxy error page */ }
      const ours = !!detail;
      if (r.status === 422 || r.status === 413 || r.status === 403 || r.status === 415) {
        throw new ScrollbackError("rejected", detail || "Scrollback can't save this.", r.status, ours);
      }
      if (r.status === 404) throw new ScrollbackError("server", "That address doesn't look like Scrollback.", 404, ours);
      throw new ScrollbackError("server", detail || `Scrollback had a problem (${r.status}). Try again.`, r.status, ours);
    }
    return (r.status === 204 ? undefined : await r.json()) as T;
  }

  const toResult = (b: ShareResponse): SaveResult => {
    if (b.followed_creator) {
      const c = b.followed_creator;
      return { kind: "following", handle: c.handle, platform: c.platform, already: b.duplicate, openUrl: creatorUrl(server, c.id) };
    }
    return {
      kind: b.duplicate ? "duplicate" : "saved", id: b.id!, status: b.status, openUrl: itemUrl(server, b.id!),
      vaultIds: b.vault_ids ?? [],
      // `added_to` comes only with duplicates; a new item was just added to every vault it's in.
      addedTo: b.added_to ?? (b.duplicate ? [] : b.vault_ids ?? []),
    };
  };

  return {
    /** GET /api/me — 200 when the token is right. Newer servers add the user and their vaults (see `Me`). */
    me: () => call<Me>("/api/me"),
    /**
     * Save a link. The backend finds the URL inside `text`; `note` is the user's own words; `vaults` (ids or names)
     * picks where it goes — leave it out for the personal vault (and for servers without vaults).
     */
    saveLink: async (url: string, note?: string, vaults?: (number | string)[]) =>
      toResult(await call<ShareResponse>("/api/reels", {
        method: "POST", body: JSON.stringify(shareBody(url, { note, vaults })),
      })),
    /** Upload a screenshot/image (multipart field `file`). A URL inside `note` becomes the item's link. */
    uploadImage: async (blob: Blob, filename: string, note?: string, vaults?: (number | string)[]) =>
      toResult(await call<ShareResponse>("/api/reels/upload", {
        method: "POST", body: uploadForm(blob, filename, { note, vaults }),
      })),
    deleteItem: (id: number) => call<void>(`/api/reels/${id}`, { method: "DELETE" }),
  };
}

export type Client = ReturnType<typeof createClient>;

/**
 * One-shot save, e.g. from Node for an end-to-end check:
 *   await saveLink({ server: "http://localhost:47699", token: "sbp_…" }, "https://example.com", { vaults: [1, "Startup crew"] })
 */
export function saveLink(settings: Settings, text: string, opts: SaveOptions & { fetch?: typeof fetch } = {}) {
  return createClient(settings, opts.fetch).saveLink(text, opts.note, opts.vaults);
}
