/** Settings live in browser.storage.local. The access code is never logged or sent anywhere but the server. */
import { browser } from "wxt/browser";
import { storage } from "wxt/utils/storage";
import { createClient, ScrollbackError, type Settings } from "./api";
import { originPattern } from "./url";

export const settingsItem = storage.defineItem<Settings>("local:settings", { fallback: { server: "", token: "" } });

export const hasHostPermission = (server: string) =>
  browser.permissions.contains({ origins: [originPattern(server)] });

/** A client for the saved settings, or a ScrollbackError explaining what's missing. */
export async function readyClient() {
  const settings = await settingsItem.getValue();
  if (!settings.server || !settings.token) throw new ScrollbackError("not_configured", "Connect Scrollback first.");
  if (!(await hasHostPermission(settings.server))) {
    throw new ScrollbackError("no_permission", `Allow the extension to reach ${new URL(settings.server).host}.`);
  }
  return createClient(settings);
}
