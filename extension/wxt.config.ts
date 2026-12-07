import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "wxt";

// One codebase → Chrome/Edge (MV3, service worker) and Firefox (MV3, event page).
export default defineConfig({
  modules: ["@wxt-dev/module-react"],
  imports: false, // explicit imports keep the code greppable
  vite: () => ({ plugins: [tailwindcss()] }),
  // The manifest version comes from package.json (WXT default), which release-please bumps on each release.
  manifest: ({ browser }) => ({
    name: "Scrollback",
    description: "Save the page you're on to your Scrollback library — then actually remember it.",
    permissions: ["storage", "activeTab", "contextMenus", "notifications", "alarms"],
    // Only the Scrollback server's origin is requested, at runtime, from the options page.
    optional_host_permissions: ["http://*/*", "https://*/*"],
    action: { default_title: "Save to Scrollback" },
    commands: {
      "save-page": {
        suggested_key: { default: "Alt+Shift+S" },
        description: "Save the current page to Scrollback",
      },
    },
    ...(browser === "firefox" && {
      browser_specific_settings: {
        gecko: {
          id: "scrollback@scrollback.app",
          strict_min_version: "128.0", // optional_host_permissions in MV3
          // Data goes only to the user's own self-hosted server — nothing is collected by the developer.
          data_collection_permissions: { required: ["none"] },
        },
      },
    }),
  }),
});
