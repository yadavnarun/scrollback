import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import { ACCEPTED_FILES } from "./src/lib/files";

export default defineConfig({
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  plugins: [
    tailwindcss(),
    react(),
    VitePWA({
      // src/lib/freshness.ts registers the worker (virtual:pwa-register) and applies updates at a safe moment.
      registerType: "prompt",
      injectRegister: false,
      strategies: "injectManifest",
      srcDir: "src",
      filename: "sw.ts",
      injectManifest: { globPatterns: ["**/*.{js,css,html,svg,png,webmanifest}", "**/*-latin-{wght,opsz}-normal*.woff2"] },
      includeAssets: ["icon.svg"],
      manifest: {
        name: "Scrollback",
        short_name: "Scrollback",
        description: "Save reels, videos, posts, articles, documents, podcasts and screenshots — and recall what you learned.",
        id: "/",
        start_url: "/",
        scope: "/",
        display: "standalone",
        display_override: ["standalone"],
        launch_handler: { client_mode: "navigate-existing" },
        background_color: "#fbf8f3",
        theme_color: "#fbf8f3",
        shortcuts: [
          { name: "Today's recall", short_name: "Recall", url: "/recall", icons: [{ src: "/icon-192.png", sizes: "192x192" }] },
          { name: "Ask your library", short_name: "Ask", url: "/ask", icons: [{ src: "/icon-192.png", sizes: "192x192" }] },
          { name: "Search", short_name: "Search", url: "/search", icons: [{ src: "/icon-192.png", sizes: "192x192" }] },
        ],
        icons: [
          { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
        // Puts the app in Android's share sheet (screenshots, recordings, documents, audio — see src/lib/files.ts).
        share_target: {
          action: "/share-target", method: "POST", enctype: "multipart/form-data",
          params: { title: "title", text: "text", url: "url", files: [{ name: "files", accept: ACCEPTED_FILES }] },
        },
      } as any,
    }),
  ],
  // API_PORT=47699 points the dev server at the demo backend (fictional library) instead of your real one.
  server: {
    proxy: {
      "/api": `http://localhost:${process.env.API_PORT || 47613}`,
      "/media": `http://localhost:${process.env.API_PORT || 47613}`,
    },
  },
  test: { environment: "node" },
} as any);
