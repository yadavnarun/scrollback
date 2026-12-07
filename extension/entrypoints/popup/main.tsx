import { createRoot } from "react-dom/client";
import "@/assets/app.css";
import { browser } from "wxt/browser";
import { Popup, type PageInfo, type PopupQueue, type VaultSource } from "./Popup";
import { ScrollbackError } from "@/utils/api";
import { flushQueue, queueItem, removeQueued, saveViaQueue } from "@/utils/queue-browser";
import { lastVaultsItem, readyClient, rememberVaults, settingsItem } from "@/utils/settings";
import { defaultSelection, vaultContext } from "@/utils/vaults";

const vaults: VaultSource = {
  load: async (client) => {
    let ctx;
    try {
      ctx = vaultContext(await client.me());
    } catch (e) {
      if (e instanceof ScrollbackError && e.code === "unauthorized") throw e;
      return null; // can't ask the server right now: the save uses the last-used vaults when it's sent
    }
    const [{ server }, last] = await Promise.all([settingsItem.getValue(), lastVaultsItem.getValue()]);
    return { ctx, selection: defaultSelection(ctx, last, server) };
  },
  remember: rememberVaults,
};

const queue: PopupQueue = {
  save: saveViaQueue,
  sendNow: flushQueue,
  remove: removeQueued,
  watch: (cb) => {
    queueItem.getValue().then(cb);
    return queueItem.watch((items) => cb(items ?? []));
  },
};

const getClient = () => readyClient({ timeoutMs: 8000 });

// Opening the popup is a good moment to retry what's waiting (ignoring backoff).
queueItem.getValue().then((items) => { if (items.length) flushQueue().catch(() => {}); });

browser.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  const page: PageInfo = { title: tab?.title ?? "", url: tab?.url ?? "", favIconUrl: tab?.favIconUrl };
  createRoot(document.getElementById("root")!).render(
    <Popup page={page} getClient={getClient}
      openOptions={() => { browser.runtime.openOptionsPage(); window.close(); }} vaults={vaults} queue={queue} />,
  );
});
