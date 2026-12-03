/** First-run onboarding: remembered per device in localStorage (wrapped — private mode can throw). */

export const WELCOME_PATH = "/welcome";
export const ONBOARDED_KEY = "scrollback.onboarded.v1";

export function isOnboarded(): boolean {
  try { return !!localStorage.getItem(ONBOARDED_KEY); } catch { return true; } // no storage → never nag
}

export function markOnboarded(how: "done" | "skipped" = "done"): void {
  try { localStorage.setItem(ONBOARDED_KEY, `${how}:${new Date().toISOString()}`); } catch { /* private mode */ }
}

export function resetOnboarding(): void {
  try { localStorage.removeItem(ONBOARDED_KEY); } catch { /* private mode */ }
}
