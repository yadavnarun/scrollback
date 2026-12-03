import { useEffect } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import "@/lib/platform"; // starts capturing `beforeinstallprompt` as soon as the shell loads
import { isOnboarded, WELCOME_PATH } from "./state";

/**
 * Sends a first-time visitor of Today ("/") to the welcome flow once. Sign-in lands on "/", so this is
 * "after sign-in on first visit". Skipped for automated browsers (screenshots/tests) and for share hand-offs.
 */
export function FirstRunGate() {
  const { pathname, search } = useLocation();
  const nav = useNavigate();
  useEffect(() => {
    if (pathname !== "/" || search.includes("shared") || isOnboarded()) return;
    if (typeof navigator !== "undefined" && (navigator.webdriver || /HeadlessChrome/.test(navigator.userAgent))) return;
    nav(WELCOME_PATH, { replace: true });
  }, [pathname, search, nav]);
  return null;
}
