/**
 * Context-menu and keyboard-shortcut saves. Feedback is a ✓ / ! badge on the toolbar icon plus a notification
 * (click it to open the item, or the options page when setup is needed).
 */
import { browser, type Browser } from "wxt/browser";
import { defineBackground } from "wxt/utils/define-background";
import { ScrollbackError, type SaveResult } from "@/utils/api";
import { fetchImage } from "@/utils/image";
import { readyClient, rememberedVaults } from "@/utils/settings";
import { displayUrl, fileName, fileTypeLabel, isSaveable, saveTarget } from "@/utils/url";

type Tab = Browser.tabs.Tab;

const MENUS = [
  { id: "save-page", title: "Save page to Scrollback", contexts: ["page"] },
  { id: "save-link", title: "Save link to Scrollback", contexts: ["link"] },
  { id: "save-selection", title: "Save page to Scrollback with “%s”", contexts: ["selection"] },
  { id: "save-image", title: "Save image to Scrollback", contexts: ["image"] },
] as const;

export default defineBackground(() => {
  browser.runtime.onInstalled.addListener(async () => {
    await browser.contextMenus.removeAll();
    for (const m of MENUS) {
      browser.contextMenus.create({ id: m.id, title: m.title, contexts: [...m.contexts], documentUrlPatterns: ["http://*/*", "https://*/*"] });
    }
  });

  browser.contextMenus.onClicked.addListener((info, tab) => {
    const pageUrl = saveTarget(info.pageUrl ?? tab?.url);
    switch (info.menuItemId) {
      case "save-link":
        // Any link: pages, and files the server fetches itself (PDF, DOCX, EPUB, MP3…).
        return run(tab, async (c, v) => c.saveLink(info.linkUrl!, undefined, v), info.linkUrl, linkLabel(info.linkUrl));
      case "save-selection":
        return run(tab, async (c, v) => c.saveLink(pageUrl!, quote(info.selectionText), v), pageUrl);
      case "save-image":
        return run(tab, async (c, v) => {
          const src = info.srcUrl!;
          const from = tab?.title ? `${tab.title} — ${pageUrl}` : pageUrl;
          const image = await fetchImage(src);
          if (image) return c.uploadImage(image.blob, image.filename, from, v);
          // Couldn't download it (CORS, auth-only image…): save the image's address instead.
          if (!isSaveable(src)) throw new ScrollbackError("rejected", "Couldn't download that image.");
          return c.saveLink(src, from ? `Image from ${from}` : undefined, v);
        }, info.srcUrl);
      default:
        return run(tab, async (c, v) => c.saveLink(pageUrl!, undefined, v), pageUrl);
    }
  });

  browser.commands.onCommand.addListener(async (command, tab) => {
    if (command !== "save-page") return;
    tab ??= (await browser.tabs.query({ active: true, currentWindow: true }))[0];
    const url = saveTarget(tab?.url);
    run(tab, async (c, v) => c.saveLink(url!, undefined, v), url);
  });

  browser.notifications.onClicked.addListener(async (id) => {
    browser.notifications.clear(id);
    if (id.startsWith("open|")) await browser.tabs.create({ url: id.slice(5) });
    else if (id.startsWith("setup|")) await browser.runtime.openOptionsPage();
  });
});

type Save = (c: Awaited<ReturnType<typeof readyClient>>, vaults: number[] | undefined) => Promise<SaveResult>;

/** Menu/shortcut saves go to the vaults last picked in the popup (still-editable ones; else Personal). */
async function run(tab: Tab | undefined, save: Save, url?: string, label?: string) {
  const tabId = tab?.id;
  try {
    if (!isSaveable(url)) throw new ScrollbackError("rejected", "Only web pages can be saved.");
    const client = await readyClient();
    const result = await save(client, await rememberedVaults(client));
    await badge(tabId, "✓", "#2f9e66");
    const title = result.kind === "following" ? `Following @${result.handle}`
      : result.kind === "duplicate" ? "Already in Scrollback" : "Saved to Scrollback";
    await notify(`open|${result.openUrl}`, title, label || tab?.title || url);
  } catch (e) {
    const err = e instanceof ScrollbackError ? e : new ScrollbackError("server", "Something went wrong. Try again.");
    await badge(tabId, "!", "#d93b26");
    const setup = err.code === "not_configured" || err.code === "no_permission" || err.code === "unauthorized";
    await notify(`${setup ? "setup" : "error"}|${Date.now()}`, "Couldn't save to Scrollback",
      setup ? `${err.message} Click to open settings.` : err.message);
    if (err.code === "not_configured" || err.code === "no_permission") await browser.runtime.openOptionsPage();
  }
}

async function badge(tabId: number | undefined, text: string, color: string) {
  await browser.action.setBadgeBackgroundColor({ color, tabId });
  await browser.action.setBadgeText({ text, tabId });
  setTimeout(() => browser.action.setBadgeText({ text: "", tabId }).catch(() => {}), 4000);
}

async function notify(id: string, title: string, message = "") {
  await browser.notifications.create(id, {
    type: "basic", iconUrl: browser.runtime.getURL("/icon/128.png"), title, message,
  }).catch(() => {}); // notifications may be blocked at the OS level; the badge still shows
}

/** Notification line for a saved link: "PDF document · paper.pdf" for files, else the short address. */
function linkLabel(url?: string): string | undefined {
  if (!url) return undefined;
  const file = fileTypeLabel(url);
  return file ? `${file} · ${fileName(url) ?? displayUrl(url)}` : displayUrl(url);
}

const quote = (s?: string) => (s?.trim() ? `“${s.trim().slice(0, 2000)}”` : undefined);
