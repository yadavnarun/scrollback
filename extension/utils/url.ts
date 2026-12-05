/** Pure URL helpers (no browser APIs) — unit-tested in url.test.ts. */

const LOCAL_HOST = /^(localhost|127\.\d+\.\d+\.\d+|\[::1\]|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|[\w-]+\.local)(:\d+)?$/i;

/**
 * Turn whatever the user typed into the server's origin: "reels.example.com/settings" → "https://reels.example.com",
 * "localhost:47613" → "http://localhost:47613". Throws on input that isn't an http(s) address.
 */
export function normalizeServer(input: string): string {
  let raw = input.trim();
  if (!raw) throw new Error("Enter your Scrollback address.");
  if (!/^[a-z][a-z\d+.-]*:\/\//i.test(raw)) {
    const host = raw.split(/[/?#]/)[0] ?? "";
    raw = (LOCAL_HOST.test(host) ? "http://" : "https://") + raw;
  }
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new Error("That doesn't look like a web address.");
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") throw new Error("Use an http:// or https:// address.");
  if (!url.hostname) throw new Error("That doesn't look like a web address.");
  return url.origin; // the app is served at the root, so any path the user pasted is dropped
}

/**
 * Host-permission match pattern for the server. Ports are left out on purpose: Firefox rejects match patterns
 * with a port, and Chrome's portless pattern already covers every port on that host.
 */
export function originPattern(server: string): string {
  const url = new URL(server);
  return `${url.protocol}//${url.hostname}/*`;
}

export const itemUrl = (server: string, id: number) => `${server}/reels/${id}`;
export const creatorUrl = (server: string, id: number) => `${server}/creators/${id}`;

/** Only real web pages can be saved — not chrome://, about:, file:, the new-tab page, etc. */
export function isSaveable(url: string | undefined | null): url is string {
  return !!url && /^https?:\/\//i.test(url);
}

/** "https://www.example.com/a/b?c" → "example.com/a/b" for the popup's page card. */
export function displayUrl(url: string): string {
  try {
    const u = new URL(url);
    const path = u.pathname === "/" ? "" : u.pathname.replace(/\/$/, "");
    return u.hostname.replace(/^www\./, "") + path;
  } catch {
    return url;
  }
}

/**
 * The address to save for the tab you're on. PDF viewers that live inside an extension
 * (`chrome-extension://…/viewer.html?file=https://…/paper.pdf`, `moz-extension://…`) are unwrapped to the file itself;
 * everything else (including Chrome's and Firefox's built-in PDF viewers, whose tab URL is already the PDF) is unchanged.
 */
export function saveTarget(url: string | undefined | null): string | undefined {
  if (!url) return undefined;
  const m = /^(chrome|moz|edge|safari-web)-extension:\/\/[^/]+\/[^?#]*\?(.*)$/i.exec(url);
  if (m) {
    const params = new URLSearchParams(m[2]!.split("#")[0]);
    for (const k of ["file", "src", "url"]) {
      const v = params.get(k);
      if (v && isSaveable(v)) return v;
    }
  }
  return url;
}

/** File extensions the server fetches and reads as a document or audio, with their short labels. */
const FILE_TYPES: Record<string, string> = {
  pdf: "PDF", docx: "DOCX", doc: "DOC", pptx: "PPTX", xlsx: "XLSX", epub: "EPUB", odt: "ODT", odp: "ODP", ods: "ODS",
  rtf: "RTF", txt: "TXT", md: "MD", markdown: "MD", csv: "CSV", json: "JSON",
  mp3: "MP3", m4a: "M4A", wav: "WAV", ogg: "OGG", opus: "OPUS", flac: "FLAC", aac: "AAC",
};
const AUDIO = new Set(["MP3", "M4A", "WAV", "OGG", "OPUS", "FLAC", "AAC"]);

/** "PDF" for https://x.org/paper.pdf (by the path's extension), null for ordinary pages. */
export function fileTypeOf(url: string | undefined | null): string | null {
  if (!url) return null;
  let path: string;
  try { path = new URL(url).pathname; } catch { return null; }
  const ext = /\.([a-z\d]{2,8})$/i.exec(path)?.[1]?.toLowerCase();
  return (ext && FILE_TYPES[ext]) || null;
}

/** "PDF document" / "MP3 audio" for a file link, null for ordinary pages. */
export function fileTypeLabel(url: string | undefined | null): string | null {
  const t = fileTypeOf(url);
  return t ? `${t} ${AUDIO.has(t) ? "audio" : "document"}` : null;
}

/** Last path segment of a file link, decoded ("Annual%20Report.pdf" → "Annual Report.pdf"). */
export function fileName(url: string): string | null {
  try {
    const seg = new URL(url).pathname.split("/").filter(Boolean).pop();
    return seg ? decodeURIComponent(seg) : null;
  } catch { return null; }
}
