import { isUnreachable } from "./outbox";

export const SHARE_CACHE = "share-inbox";

/** Where the service worker sends the user after a POST share; files wait in the share-inbox cache. */
export function shareRedirect(fields: { title?: string | null; text?: string | null; url?: string | null }, files: number): string {
  const p = new URLSearchParams();
  if (files > 0) p.set("files", String(files));
  for (const k of ["title", "text", "url"] as const) {
    const v = fields[k];
    if (v && v.trim()) p.set(k, v.trim());
  }
  const q = p.toString();
  return q ? `/share?${q}` : "/share";
}

const LABELS: Record<string, string> = {
  instagram: "Instagram", youtube: "YouTube", x: "X", reddit: "Reddit", hn: "Hacker News", web: "Web", image: "Screenshot",
  video: "Screen recording", note: "Saved answer",
};

export function kindLabel(kind: string): string {
  return LABELS[kind] ?? kind;
}

export type InboxCache = {
  match: (key: string) => Promise<Response | undefined>;
  delete: (key: string) => Promise<boolean>;
};

/** Upload shared files one by one; each leaves the inbox only after its upload succeeded. */
export async function takeAndUpload<T>(cache: InboxCache, n: number, upload: (f: File) => Promise<T>,
  onReject?: (file: File, err: unknown) => void): Promise<T[]> {
  const results: T[] = [];
  for (let i = 0; i < n; i++) {
    const key = `/share-inbox/${i}`;
    const r = await cache.match(key);
    if (!r) continue;
    const name = decodeURIComponent(r.headers.get("x-filename") || `shared-${i}`);
    const file = new File([await r.blob()], name, { type: r.headers.get("content-type") || "image/jpeg" });
    try {
      results.push(await upload(file));
    } catch (e: any) {
      const status = typeof e?.status === "number" ? e.status : 0;
      if (status === 401 || isUnreachable(status)) throw e; // keep it for later
      // rejected for good (too large, 415 not an image or video) — drop it so the others still upload
      onReject?.(file, e);
    }
    await cache.delete(key);
  }
  return results;
}
