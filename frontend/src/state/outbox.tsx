import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { onOutboxEvent, outboxAdd, outboxCount, outboxReplay, type Pending } from "../lib/outbox";

// The queue lives in the service worker (Workbox background sync, see src/sw.ts); this just mirrors
// its size for the UI and nudges it to replay where the browser has no Background Sync.

type Ctx = { count: number; queue: (p: Pending) => Promise<void>; flush: () => Promise<number>; dropped: string | null; clearDropped: () => void };
const OutboxCtx = createContext<Ctx>({ count: 0, queue: async () => {}, flush: async () => 0, dropped: null, clearDropped: () => {} });

export function OutboxProvider({ children }: { children: ReactNode }) {
  const [count, setCount] = useState(0);
  const [dropped, setDropped] = useState<string | null>(null);
  const refresh = useCallback(async () => { setCount(await outboxCount()); }, []);
  const flush = useCallback(async () => {
    const n = await outboxReplay();
    await refresh();
    return n;
  }, [refresh]);
  const queue = useCallback(async (p: Pending) => {
    await outboxAdd(p); // throws if it couldn't be kept — the share page shows that
    await refresh();
  }, [refresh]);

  useEffect(() => {
    const off = onOutboxEvent((e) => {
      if (e.type === "outbox:dropped") setDropped(e.message);
      refresh();
    });
    flush(); // app start
    const on = () => flush();
    const onVisible = () => { if (document.visibilityState === "visible") flush(); };
    addEventListener("online", on);
    document.addEventListener("visibilitychange", onVisible);
    const t = setInterval(flush, 60000);
    return () => { off(); removeEventListener("online", on); document.removeEventListener("visibilitychange", onVisible); clearInterval(t); };
  }, [flush, refresh]);

  return <OutboxCtx.Provider value={{ count, queue, flush, dropped, clearDropped: () => setDropped(null) }}>{children}</OutboxCtx.Provider>;
}

export const useOutbox = () => useContext(OutboxCtx);
