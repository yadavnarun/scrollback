import { createRoot } from "react-dom/client";
import "@/assets/app.css";
import { browser } from "wxt/browser";
import { Popup, type PageInfo } from "./Popup";
import { readyClient } from "@/utils/settings";

browser.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  const page: PageInfo = { title: tab?.title ?? "", url: tab?.url ?? "", favIconUrl: tab?.favIconUrl };
  createRoot(document.getElementById("root")!).render(
    <Popup page={page} getClient={readyClient} openOptions={() => { browser.runtime.openOptionsPage(); window.close(); }} />,
  );
});
