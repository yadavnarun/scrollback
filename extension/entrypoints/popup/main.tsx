import { createRoot } from "react-dom/client";
import "@/assets/app.css";
import { browser } from "wxt/browser";
import { Popup, type PageInfo, type VaultSource } from "./Popup";
import { lastVaultsItem, loadVaults, readyClient, rememberVaults, settingsItem } from "@/utils/settings";
import { defaultSelection } from "@/utils/vaults";

const vaults: VaultSource = {
  load: async (client) => {
    const ctx = await loadVaults(client);
    const [{ server }, last] = await Promise.all([settingsItem.getValue(), lastVaultsItem.getValue()]);
    return { ctx, selection: defaultSelection(ctx, last, server) };
  },
  remember: rememberVaults,
};

browser.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  const page: PageInfo = { title: tab?.title ?? "", url: tab?.url ?? "", favIconUrl: tab?.favIconUrl };
  createRoot(document.getElementById("root")!).render(
    <Popup page={page} getClient={readyClient} openOptions={() => { browser.runtime.openOptionsPage(); window.close(); }}
      vaults={vaults} />,
  );
});
