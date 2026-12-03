/**
 * Platform / browser detection for first-run setup, plus early capture of `beforeinstallprompt`.
 *
 * Importing this module starts listening for `beforeinstallprompt` (Chromium only) so the one-tap install
 * prompt can be offered later. Import it as early as possible: `import "./lib/platform";` in main.tsx.
 *
 * Testing: `?platform=android|ios|firefox-android|desktop` overrides detection (see `currentPlatform`).
 */
import { useSyncExternalStore } from "react";

/** The four setup paths the onboarding offers. */
export type PlatformKey = "android" | "ios" | "firefox-android" | "desktop";
export const PLATFORM_KEYS: PlatformKey[] = ["android", "ios", "firefox-android", "desktop"];

export type Os = "android" | "ios" | "mac" | "windows" | "linux" | "chromeos" | "other";
export type Browser = "chrome" | "edge" | "samsung" | "firefox" | "safari" | "opera" | "other";

export type Platform = {
  key: PlatformKey;
  os: Os;
  browser: Browser;
  /** a phone or tablet */
  mobile: boolean;
  /** true when `?platform=` forced it */
  overridden?: boolean;
};

export type DetectHints = { maxTouchPoints?: number };

/** Pure UA parsing (tested). iPadOS 13+ pretends to be a Mac; touch points give it away. */
export function detectPlatform(ua: string, hints: DetectHints = {}): Platform {
  const s = ua || "";
  const touch = (hints.maxTouchPoints ?? 0) > 1;

  let os: Os = "other";
  if (/Android/i.test(s)) os = "android";
  else if (/iPhone|iPad|iPod/i.test(s) || (/Macintosh/i.test(s) && touch)) os = "ios";
  else if (/CrOS/.test(s)) os = "chromeos";
  else if (/Macintosh|Mac OS X/i.test(s)) os = "mac";
  else if (/Windows/i.test(s)) os = "windows";
  else if (/Linux|X11/i.test(s)) os = "linux";

  let browser: Browser = "other";
  if (os === "ios") {
    // every iOS browser is WebKit underneath; the brand still decides where the menus are
    if (/CriOS/.test(s)) browser = "chrome";
    else if (/EdgiOS/.test(s)) browser = "edge";
    else if (/FxiOS/.test(s)) browser = "firefox";
    else if (/OPiOS|OPT\//.test(s)) browser = "opera";
    else if (/Safari/.test(s) || /AppleWebKit/.test(s)) browser = "safari";
  } else if (/SamsungBrowser/.test(s)) browser = "samsung";
  else if (/EdgA?\//.test(s)) browser = "edge";
  else if (/OPR\/|Opera/.test(s)) browser = "opera";
  else if (/Firefox\//.test(s)) browser = "firefox";
  else if (/Chrome\/|Chromium\//.test(s)) browser = "chrome";
  else if (/Safari\//.test(s)) browser = "safari";

  const mobile = os === "android" || os === "ios";
  const key: PlatformKey =
    os === "ios" ? "ios"
      : os === "android" ? (browser === "firefox" ? "firefox-android" : "android")
        : "desktop";
  return { key, os, browser, mobile };
}

/** Parse a `?platform=` override. Unknown values are ignored. */
export function platformOverride(search: string): PlatformKey | null {
  const v = new URLSearchParams(search).get("platform");
  return v && (PLATFORM_KEYS as string[]).includes(v) ? (v as PlatformKey) : null;
}

const FORCED: Record<PlatformKey, Omit<Platform, "key">> = {
  android: { os: "android", browser: "chrome", mobile: true },
  "firefox-android": { os: "android", browser: "firefox", mobile: true },
  ios: { os: "ios", browser: "safari", mobile: true },
  desktop: { os: "mac", browser: "chrome", mobile: false },
};

/** This device, honouring `?platform=` for testing. */
export function currentPlatform(search = typeof location !== "undefined" ? location.search : ""): Platform {
  const forced = platformOverride(search);
  if (forced) return { key: forced, ...FORCED[forced], overridden: true };
  if (typeof navigator === "undefined") return { key: "desktop", os: "other", browser: "other", mobile: false };
  return detectPlatform(navigator.userAgent, { maxTouchPoints: navigator.maxTouchPoints });
}

/** Running as an installed app (home-screen / dock / app window). */
export function isStandalone(): boolean {
  try {
    return matchMedia("(display-mode: standalone)").matches || matchMedia("(display-mode: window-controls-overlay)").matches
      || (navigator as Navigator & { standalone?: boolean }).standalone === true;
  } catch { return false; }
}

export const BROWSER_NAME: Record<Browser, string> = {
  chrome: "Chrome", edge: "Edge", samsung: "Samsung Internet", firefox: "Firefox", safari: "Safari", opera: "Opera", other: "your browser",
};

/* ---------------------------------------------------------------------------------------------
 * Install prompt (Chromium: Chrome, Edge, Samsung Internet, Opera)
 * ------------------------------------------------------------------------------------------- */

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
};

type InstallState = { available: boolean; installed: boolean };
let deferred: BeforeInstallPromptEvent | null = null;
let state: InstallState = { available: false, installed: false };
const subs = new Set<() => void>();
const set = (next: Partial<InstallState>) => { state = { ...state, ...next }; subs.forEach((f) => f()); };

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); // keep it for our own button instead of the browser's mini-infobar
    deferred = e as BeforeInstallPromptEvent;
    set({ available: true });
  });
  window.addEventListener("appinstalled", () => { deferred = null; set({ available: false, installed: true }); });
}

/** Show the browser's install dialog, if it offered one. */
export async function promptInstall(): Promise<"accepted" | "dismissed" | "unavailable"> {
  const e = deferred;
  if (!e) return "unavailable";
  deferred = null; // an event can only be used once
  set({ available: false });
  try {
    await e.prompt();
    const { outcome } = await e.userChoice;
    if (outcome === "accepted") set({ installed: true });
    return outcome;
  } catch { return "unavailable"; }
}

/** `{ available, installed }` — re-renders when the browser offers the prompt or the app gets installed. */
export function useInstallPrompt(): InstallState {
  return useSyncExternalStore(
    (f) => { subs.add(f); return () => { subs.delete(f); }; },
    () => state,
    () => state,
  );
}
