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
