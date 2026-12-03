/**
 * Minimal Scrollback API client. Auth is the app's access code (APP_TOKEN) as a bearer token; cookies are never sent.
 * Contract: backend/app/auth.py (Bearer), backend/app/api/reels.py (POST /api/reels, POST /api/reels/upload).
 */
import { creatorUrl, itemUrl } from "./url";

export type Settings = { server: string; token: string };

export type ErrorCode = "not_configured" | "no_permission" | "unreachable" | "unauthorized" | "rejected" | "server";

export class ScrollbackError extends Error {
  constructor(public code: ErrorCode, message: string, public status?: number) {
    super(message);
    this.name = "ScrollbackError";
  }
}

/** What the server said, in the shape the UI needs. `openUrl` is where "Open in Scrollback" goes. */
export type SaveResult =
  | { kind: "saved" | "duplicate"; id: number; status: string; openUrl: string }
  | { kind: "following"; handle: string; platform: string; already: boolean; openUrl: string };

type ShareResponse = {
  id?: number; status: string; duplicate: boolean;
  followed_creator?: { id: number; handle: string; platform: string };
};

export const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif", "image/heic", "image/heif"];

export function createClient(settings: Settings, fetchImpl: typeof fetch = (...a) => fetch(...a)) {
  if (!settings.server || !settings.token) throw new ScrollbackError("not_configured", "Connect Scrollback first.");
  const { server, token } = settings;

  async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${token}`);
    headers.set("Accept", "application/json");
    if (typeof init.body === "string") headers.set("Content-Type", "application/json");
    let r: Response;
    try {
      r = await fetchImpl(`${server}${path}`, { ...init, headers, credentials: "omit" });
    } catch {
      throw new ScrollbackError("unreachable", `Can't reach ${new URL(server).host}. Is Scrollback running?`);
    }
    if (r.status === 401) throw new ScrollbackError("unauthorized", "Wrong access code.", 401);
    if (!r.ok) {
      let detail = "";
      try {
        const b = await r.json();
        detail = typeof b.detail === "string" ? b.detail : "";
      } catch { /* not JSON — e.g. a proxy error page */ }
      if (r.status === 422 || r.status === 413) throw new ScrollbackError("rejected", detail || "Scrollback can't save this.", r.status);
      if (r.status === 404) throw new ScrollbackError("server", "That address doesn't look like Scrollback.", 404);
      throw new ScrollbackError("server", detail || `Scrollback had a problem (${r.status}). Try again.`, r.status);
    }
    return (r.status === 204 ? undefined : await r.json()) as T;
  }

  const toResult = (b: ShareResponse): SaveResult => {
    if (b.followed_creator) {
      const c = b.followed_creator;
      return { kind: "following", handle: c.handle, platform: c.platform, already: b.duplicate, openUrl: creatorUrl(server, c.id) };
    }
    return { kind: b.duplicate ? "duplicate" : "saved", id: b.id!, status: b.status, openUrl: itemUrl(server, b.id!) };
  };

  return {
    /** GET /api/me — 200 when the access code is right. */
    me: () => call<{ ok: boolean }>("/api/me"),
    /** Save a link. The backend finds the URL inside `text`; `note` is the user's own words. */
    saveLink: async (url: string, note?: string) =>
      toResult(await call<ShareResponse>("/api/reels", {
        method: "POST", body: JSON.stringify({ text: url, note: note?.trim() || undefined }),
      })),
    /** Upload a screenshot/image (multipart field `file`). A URL inside `note` becomes the item's link. */
    uploadImage: async (blob: Blob, filename: string, note?: string) => {
      const fd = new FormData();
      fd.append("file", blob, filename);
      if (note?.trim()) fd.append("note", note.trim());
      return toResult(await call<ShareResponse>("/api/reels/upload", { method: "POST", body: fd }));
    },
    deleteItem: (id: number) => call<void>(`/api/reels/${id}`, { method: "DELETE" }),
  };
}

export type Client = ReturnType<typeof createClient>;
