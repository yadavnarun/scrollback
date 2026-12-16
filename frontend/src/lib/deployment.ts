/**
 * How this Scrollback runs — Docker (`docker compose`, settings in .env next to docker-compose.yml) or natively on a
 * Mac (deploy/run.sh, settings in backend/.env) — so help text names the right file, command and machine.
 * `/api/settings` reports it; it's remembered on the device so offline screens ("Can't reach …") still say it right.
 */
export type Deployment = "docker" | "native";

const KEY = "scrollback.deployment.v1";
let known: Deployment | null | undefined; // undefined = not read from storage yet

export function rememberDeployment(d: Deployment | null | undefined): void {
  if (d !== "docker" && d !== "native") return;
  known = d;
  try { localStorage.setItem(KEY, d); } catch { /* private mode */ }
}

/** The deployment last reported by the server, or null if this device hasn't heard yet. */
export function currentDeployment(): Deployment | null {
  if (known === undefined) {
    try { const v = localStorage.getItem(KEY); known = v === "docker" || v === "native" ? v : null; } catch { known = null; }
  }
  return known;
}

/** "your Mac" natively, "your server" in Docker or when unknown. */
export function serverName(d: Deployment | null = currentDeployment()): string {
  return d === "native" ? "your Mac" : "your server";
}

/** Capitalised, for the start of a sentence ("Your Mac can't be reached…"). */
export function ServerName(d: Deployment | null = currentDeployment()): string {
  const s = serverName(d);
  return s[0].toUpperCase() + s.slice(1);
}

/** The machine as a short label: "Mac" / "Server" ("Server unreachable · 2 waiting on this phone"). */
export function hostLabel(d: Deployment | null = currentDeployment()): string {
  return d === "native" ? "Mac" : "Server";
}

/** Where keys and machine settings go. */
export function envFile(d: Deployment | null = currentDeployment()): string {
  return d === "docker" ? ".env" : d === "native" ? "backend/.env" : ".env";
}

/** Where that file lives, in words, for a sentence: "next to docker-compose.yml" / "in the Scrollback folder". */
export function envFileWhere(d: Deployment | null = currentDeployment()): string {
  return d === "docker" ? "next to docker-compose.yml" : d === "native" ? "in your Scrollback folder" : "on your server";
}

/** The command that restarts everything after editing the env file. */
export function restartCommand(d: Deployment | null = currentDeployment()): string {
  return d === "native" ? "deploy/scrollback restart" : "docker compose up -d";
}

const DOCS = "https://github.com/yadavnarun/scrollback/blob/main/docs";

/** How to put HTTPS in front of it (phones only install and share to a secure site): the Cloudflare Tunnel steps for
 *  the Mac, the Docker HTTPS section otherwise. */
export function httpsDocsUrl(d: Deployment | null = currentDeployment()): string {
  return d === "native" ? `${DOCS}/mac-setup.md#reach-it-from-your-phone-cloudflare-tunnel` : `${DOCS}/self-hosting.md#https-for-your-phone`;
}

/** True on plain HTTP from another machine (http://192.168.x.x): no service worker, so no install, share or push.
 *  localhost counts as secure. */
export function insecureContext(w: { isSecureContext?: boolean } | undefined = typeof window === "undefined" ? undefined : window): boolean {
  return !!w && w.isSecureContext === false;
}

/** Test hook. */
export function resetDeployment(): void {
  known = undefined;
  try { localStorage.removeItem(KEY); } catch { /* private mode */ }
}
