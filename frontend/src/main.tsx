import React from "react";
import ReactDOM from "react-dom/client";
import { PersistQueryClientProvider } from "@tanstack/react-query-persist-client";
import { createBrowserRouter, RouterProvider, ScrollRestoration } from "react-router-dom";
import App from "./App";
import { ConfirmHost } from "./components/confirm";
import { Toaster } from "./components/ui/sonner";
import { TooltipProvider } from "./components/ui/tooltip";
import { keepFresh } from "./lib/freshness";
import { persistOptions, queryClient } from "./lib/query";
import "./app.css"; // also pulls in the legacy page CSS (styles.css) as a cascade layer

keepFresh();

// A data router gives us scroll restoration (back returns to the same spot) and view transitions.
const router = createBrowserRouter([{ path: "*", element: <><App /><ScrollRestoration /></> }], {
  future: { v7_relativeSplatPath: true, v7_fetcherPersist: true, v7_normalizeFormMethod: true, v7_partialHydration: true, v7_skipActionErrorRevalidation: true },
});

// A bottom sheet pushes one history entry so the phone's Back gesture closes it (see <Sheet>). If something inside the
// sheet navigates ("Open", "Save"), that entry is *replaced* instead of left behind, so one Back still leaves the page.
const navigate = router.navigate.bind(router);
router.navigate = ((to: unknown, opts?: Record<string, unknown>) => {
  if (typeof to !== "number" && to != null && window.history.state?.sheet && !opts?.replace) opts = { ...opts, replace: true };
  return (navigate as (to: unknown, opts?: unknown) => Promise<void>)(to, opts);
}) as typeof router.navigate;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <PersistQueryClientProvider client={queryClient} persistOptions={persistOptions}>
      <TooltipProvider delayDuration={400}>
        <RouterProvider router={router} future={{ v7_startTransition: true }} />
        <Toaster />
        <ConfirmHost />
      </TooltipProvider>
    </PersistQueryClientProvider>
  </React.StrictMode>,
);
