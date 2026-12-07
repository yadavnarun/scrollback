/** Settings live in browser.storage.local. The access token is never logged or sent anywhere but the server. */
import { browser } from "wxt/browser";
import { storage } from "wxt/utils/storage";
import { createClient, ScrollbackError, type Client, type ClientOptions, type Settings } from "./api";
import { normalizeToken } from "./token";
import { originPattern } from "./url";
import { defaultSelection, vaultContext, vaultsForRequest, type LastVaults, type VaultContext } from "./vaults";

export const settingsItem = storage.defineItem<Settings>("local:settings", { fallback: { server: "", token: "" } });

/** The vaults the last save went to (popup), reused as the default next time and by menu/shortcut saves. */
export const lastVaultsItem = storage.defineItem<LastVaults | null>("local:lastVaults", { fallback: null });

export const hasHostPermission = (server: string) =>
  browser.permissions.contains({ origins: [originPattern(server)] });

/** A client for the saved settings, or a ScrollbackError explaining what's missing. */
export async function readyClient(opts: ClientOptions = {}) {
  const saved = await settingsItem.getValue();
  const settings = { server: saved.server, token: normalizeToken(saved.token) };
  if (!settings.server || !settings.token) throw new ScrollbackError("not_configured", "Connect Scrollback first.");
  if (!(await hasHostPermission(settings.server))) {
    throw new ScrollbackError("no_permission", `Allow the extension to reach ${new URL(settings.server).host}.`);
  }
  return createClient(settings, undefined, opts);
}

/**
 * The user's vaults via GET /api/me, or null when the server predates vaults or the call fails for any reason other
 * than a wrong token (that one is rethrown so the UI can send the user to settings).
 */
export async function loadVaults(client: Client): Promise<VaultContext | null> {
  try {
    return vaultContext(await client.me());
  } catch (e) {
    if (e instanceof ScrollbackError && e.code === "unauthorized") throw e;
    return null;
  }
}

export async function rememberVaults(ctx: VaultContext | null, ids: number[]) {
  const { server } = await settingsItem.getValue();
  if (ctx && ids.length) await lastVaultsItem.setValue({ server, userId: ctx.userId, ids });
}

/** For saves without a picker (context menu, shortcut): the last-used vaults, if they're still valid. */
export async function rememberedVaults(client: Client): Promise<number[] | undefined> {
  let ctx: VaultContext | null;
  try {
    ctx = await loadVaults(client);
  } catch {
    return undefined; // the save itself will report the auth problem
  }
  const { server } = await settingsItem.getValue();
  return vaultsForRequest(ctx, defaultSelection(ctx, await lastVaultsItem.getValue(), server));
}
