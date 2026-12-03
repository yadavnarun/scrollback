/**
 * Keep the installed app on the latest version. A PWA can stay open for days, and the browser only
 * looks for a new service worker on a full load — so check whenever the app comes back to the
 * foreground (and every 30 min). Registration and update detection are vite-plugin-pwa's
 * `registerSW` (workbox-window underneath); a new version then waits until a safe moment — the next
 * navigation, or when the app is hidden — and is never applied while the user has typed something.
 */
import { registerSW } from "virtual:pwa-register";

const CHECK_EVERY = 30 * 60 * 1000;

type Doc = Pick<Document, "activeElement" | "querySelector">;

/** Unsent text in a focused field — a reload would throw it away. */
export function isTyping(doc: Pick<Document, "activeElement">): boolean {
  const el = doc.activeElement as HTMLInputElement | HTMLTextAreaElement | null;
  return !!el && /^(INPUT|TEXTAREA)$/.test(el.tagName) && !!el.value;
}

export function isBusy(doc: Doc, path: string): boolean {
  return isTyping(doc) || !!doc.querySelector(".backdrop") || /^\/(recall|share)/.test(path);
}

export type PolicyEnv = { hidden(): boolean; typing(): boolean; busy(): boolean; apply(): void };

/** When to apply a waiting update. Pure, so it can be tested without a browser. */
export function updatePolicy(env: PolicyEnv) {
  let waiting = false;
  const go = () => { waiting = false; env.apply(); };
  return {
    get waiting() { return waiting; },
    /** A new version is installed and waiting. */
    ready() { waiting = true; if (env.hidden() && !env.typing()) go(); },
    /** The app went to the background. */
    hidden() { if (waiting && !env.typing()) go(); },
    /** The user moved to another screen inside the app. */
    navigated() { if (waiting && !env.hidden() && !env.busy()) go(); },
  };
}

export function keepFresh() {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  const hadController = !!navigator.serviceWorker.controller; // false on the very first install: nothing to refresh
  let applying = false;
  let reloadOnly = false;

  const updateSW = registerSW({
    immediate: true,
    onNeedRefresh: () => policy.ready(),
    onRegisteredSW(_url, reg) {
      if (!reg) return;
      const check = () => { if (navigator.onLine !== false) reg.update().catch(() => {}); };
      setInterval(check, CHECK_EVERY);
      document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); });
    },
  });

  const policy = updatePolicy({
    hidden: () => document.visibilityState === "hidden",
    typing: () => isTyping(document),
    busy: () => isBusy(document, location.pathname),
    apply: () => {
      applying = true;
      if (reloadOnly) location.reload();
      else updateSW(true); // SKIP_WAITING → the new worker takes over → reload (below, and in registerSW)
    },
  });

  // The new worker took control: reload now if we asked for it, else at the next safe moment.
  // (Also covers an update applied from another tab, or by an older worker that took over by itself.)
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!hadController) return;
    if (applying) { location.reload(); return; }
    reloadOnly = true;
    policy.ready();
  });

  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") policy.hidden(); });

  // In-app navigation (react-router uses pushState): the Navigation API sees it; elsewhere, poll.
  const nav = (globalThis as any).navigation as EventTarget | undefined;
  if (nav?.addEventListener) nav.addEventListener("currententrychange", () => policy.navigated());
  else {
    let last = location.pathname;
    setInterval(() => {
      if (location.pathname !== last) { last = location.pathname; policy.navigated(); }
    }, 1000);
  }
  addEventListener("popstate", () => policy.navigated());
}
