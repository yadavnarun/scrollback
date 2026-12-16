/**
 * Context-menu and keyboard-shortcut saves, and the offline queue's home: every save (these, and the popup's, which
 * arrive as messages) is queued in storage.local first, then sent. What can't be sent yet is retried on startup, on a
 * 1-minute alarm while anything is waiting (each item backs off 1 → 30 min), when the popup opens, after settings are
 * saved and on "Send now". Feedback: a ✓ / ! flash or the number waiting on the toolbar badge, plus notifications
 * (click to open the item, or the options page when setup is needed).
 */
import { browser, type Browser } from "wxt/browser";
import { defineBackground } from "wxt/utils/define-background";
import { ScrollbackError } from "@/utils/api";
import { badgeState, createQueue, type Outcome, type QueueDraft, type QueueItem } from "@/utils/queue";
import { browserSender, browserStore, imageDraft, queueItem, queueLockItem, type FlushReply, type QueueMessage,
  type SaveReply } from "@/utils/queue-browser";
import { displayUrl, fileName, fileTypeLabel, isSaveable, saveTarget } from "@/utils/url";

type Tab = Browser.tabs.Tab;

const MENUS = [
  { id: "save-page", title: "Save page to Scrollback", contexts: ["page"] },
  { id: "save-link", title: "Save link to Scrollback", contexts: ["link"] },
  { id: "save-selection", title: "Save page to Scrollback with “%s”", contexts: ["selection"] },
  { id: "save-image", title: "Save image to Scrollback", contexts: ["image"] },
] as const;

const ALARM = "scrollback-flush";

export default defineBackground(() => {
  const queue = createQueue({ store: browserStore, sender: browserSender });
  // Only one background context runs at a time, so a lock found now was left by a killed service worker.
  const started = queueLockItem.setValue(null);

  /** Flush, then tell the user about items that were uploaded late or rejected. `fresh` is the save that triggered it. */
  async function flush(force: boolean, fresh?: string) {
    await started;
    const report = await queue.flush({ force });
    const late = report.sent.filter((i) => i.id !== fresh);
    if (late.length) {
      await notify(late.length === 1 ? `open|${openUrl(report.outcomes[late[0]!.id])}` : `info|${Date.now()}`,
        late.length === 1 ? "Uploaded to Scrollback" : `Uploaded ${late.length} saves to Scrollback`,
        late.length === 1 ? labelOf(late[0]!) : "They were waiting on this device until Scrollback was reachable.");
    }
    for (const { item, message } of report.dropped) {
      if (item.id === fresh) continue; // reported by the caller
      await notify(`error|${item.id}`, "Couldn't save to Scrollback", `${labelOf(item)} — ${message}`);
    }
    await sync(report.remaining);
    return report;
  }

  /** Badge + alarm follow the queue: number waiting (neutral), "!" when blocked on settings, alarm only while non-empty. */
  let flashing = false;
  async function sync(items?: QueueItem[]) {
    items ??= await queue.list();
    if (!flashing) await setBadge(badgeState(items));
    if (items.length) {
      if (!(await browser.alarms.get(ALARM))) await browser.alarms.create(ALARM, { periodInMinutes: 1, delayInMinutes: 1 });
    } else {
      await browser.alarms.clear(ALARM);
    }
  }

  /** Save from a menu or the shortcut: queue it, try it, and say what happened. */
  async function save(make: () => Promise<QueueDraft> | QueueDraft) {
    let draft: QueueDraft;
    try {
      draft = await make();
      if (draft.kind === "link" && !isSaveable(draft.url)) throw new ScrollbackError("rejected", "Only web pages can be saved.");
    } catch (e) {
      await flash("!", "#d93b26");
      return notify(`error|${Date.now()}`, "Couldn't save to Scrollback", e instanceof Error ? e.message : String(e));
    }
    const { item } = await queue.enqueue(draft);
    const report = await flush(true, item.id);
    const outcome = report.outcomes[item.id] ?? waitingOffline;
    const label = labelOf(item);
    switch (outcome.status) {
      case "sent": {
        const r = outcome.result;
        await flash("✓", "#2f9e66");
        return notify(`open|${r.openUrl}`, r.kind === "following" ? `Following @${r.handle}`
          : r.kind === "duplicate" ? "Already in Scrollback" : "Saved to Scrollback", label);
      }
      case "dropped":
        await flash("!", "#d93b26");
        return notify(`error|${item.id}`, "Couldn't save to Scrollback", `${label} — ${outcome.message}`);
      case "waiting":
        if (outcome.reason === "offline") {
          return notify(`info|${item.id}`, "Saved on this device",
            `It'll upload when Scrollback is reachable. (${outcome.message})`);
        }
        await notify(`setup|${item.id}`, "Saved on this device — Scrollback needs attention", outcome.reason === "auth"
          ? `The access token needs fixing; it'll upload after that. Click to open settings.`
          : `${outcome.message} It'll upload once you're connected. Click to open settings.`);
        if (outcome.reason === "setup") await browser.runtime.openOptionsPage();
    }
  }

  async function flash(text: string, color: string) {
    flashing = true;
    await setBadge({ text, color, title: "Save to Scrollback" });
    setTimeout(() => { flashing = false; sync().catch(() => {}); }, 4000);
  }

  browser.runtime.onInstalled.addListener(async ({ reason }) => {
    if (reason === "install") browser.runtime.openOptionsPage().catch(() => {});  // first thing: connect it
    await browser.contextMenus.removeAll();
    for (const m of MENUS) {
      browser.contextMenus.create({ id: m.id, title: m.title, contexts: [...m.contexts], documentUrlPatterns: ["http://*/*", "https://*/*"] });
    }
    await flush(true);
  });
  browser.runtime.onStartup.addListener(() => { flush(true).catch(() => {}); });
  browser.alarms.onAlarm.addListener((alarm) => { if (alarm.name === ALARM) flush(false).catch(() => {}); });
  queueItem.watch((items) => { sync(items ?? []).catch(() => {}); });

  browser.contextMenus.onClicked.addListener((info, tab) => {
    const pageUrl = saveTarget(info.pageUrl ?? tab?.url);
    switch (info.menuItemId) {
      case "save-link":
        // Any link: pages, and files the server fetches itself (PDF, DOCX, EPUB, MP3…).
        return save(() => ({ kind: "link", url: info.linkUrl!, vaults: "last-used", title: linkLabel(info.linkUrl) }));
      case "save-selection":
        return save(() => ({ kind: "link", url: pageUrl!, note: quote(info.selectionText), vaults: "last-used", title: tab?.title }));
      case "save-image":
        return save(() => imageDraft(info.srcUrl!, tab?.title ? `${tab.title} — ${pageUrl}` : pageUrl, "last-used",
          tab?.title ? `Image · ${tab.title}` : `Image · ${displayUrl(info.srcUrl!)}`));
      default:
        return save(() => ({ kind: "link", url: pageUrl!, vaults: "last-used", title: pageTitle(tab, pageUrl) }));
    }
  });

  browser.commands.onCommand.addListener(async (command, tab) => {
    if (command !== "save-page") return;
    tab ??= (await browser.tabs.query({ active: true, currentWindow: true }))[0];
    const url = saveTarget(tab?.url);
    save(() => ({ kind: "link", url: url!, vaults: "last-used", title: pageTitle(tab, url) }));
  });

  browser.notifications.onClicked.addListener(async (id) => {
    browser.notifications.clear(id);
    if (id.startsWith("open|")) await browser.tabs.create({ url: id.slice(5) });
    else if (id.startsWith("setup|")) await browser.runtime.openOptionsPage();
  });

  // sendResponse + `return true` (not a returned Promise): works in every Chrome version and Firefox.
  browser.runtime.onMessage.addListener((msg: QueueMessage, _sender, sendResponse) => {
    if (msg?.type === "scrollback:save") {
      (async (): Promise<SaveReply> => {
        const { item } = await queue.enqueue(msg.draft);
        const report = await flush(true, item.id);
        const outcome = report.outcomes[item.id] ?? waitingOffline;
        if (outcome.status === "sent") await flash("✓", "#2f9e66");
        return { id: item.id, outcome };
      })().then(sendResponse, (e) => sendResponse({ id: "", outcome: { status: "waiting", reason: "offline", message: String(e) } }));
      return true;
    }
    if (msg?.type === "scrollback:flush") {
      flush(true).then(
        (r): FlushReply => ({ sent: r.sent.length, dropped: r.dropped.length, remaining: r.remaining.length }),
      ).then(sendResponse, () => sendResponse({ sent: 0, dropped: 0, remaining: -1 }));
      return true;
    }
    if (msg?.type === "scrollback:remove") {
      queue.remove(msg.id).then(() => sendResponse(), () => sendResponse());
      return true;
    }
    return false;
  });

  sync().catch(() => {}); // badge after a browser restart / extension update
});

const waitingOffline: Outcome = { status: "waiting", reason: "offline", message: "Another upload is in progress." };

const openUrl = (o: Outcome | undefined) => (o?.status === "sent" ? o.result.openUrl : "");

async function setBadge({ text, color, title }: { text: string; color: string; title: string }) {
  await browser.action.setBadgeBackgroundColor({ color });
  await browser.action.setBadgeText({ text });
  await browser.action.setTitle({ title });
}

async function notify(id: string, title: string, message = "") {
  await browser.notifications.create(id, {
    type: "basic", iconUrl: browser.runtime.getURL("/icon/128.png"), title, message,
  }).catch(() => {}); // notifications may be blocked at the OS level; the badge still shows
}

/** What a queued item is called in notifications: its title, else the short address. */
const labelOf = (i: QueueItem) => i.title || displayUrl(i.url);

const pageTitle = (tab: Tab | undefined, url?: string) => tab?.title || (url ? linkLabel(url) : undefined);

/** Notification line for a saved link: "PDF document · paper.pdf" for files, else the short address. */
function linkLabel(url?: string): string | undefined {
  if (!url) return undefined;
  const file = fileTypeLabel(url);
  return file ? `${file} · ${fileName(url) ?? displayUrl(url)}` : displayUrl(url);
}

const quote = (s?: string) => (s?.trim() ? `“${s.trim().slice(0, 2000)}”` : undefined);
