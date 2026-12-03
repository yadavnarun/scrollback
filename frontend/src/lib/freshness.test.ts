import { afterEach, describe, expect, it, vi } from "vitest";

const registerSW = vi.fn();
vi.mock("virtual:pwa-register", () => ({ registerSW: (o: unknown) => registerSW(o) }));

const { isBusy, isTyping, keepFresh, updatePolicy } = await import("./freshness");

const doc = (active: { tagName: string; value?: string } | null, sheet = false) =>
  ({ activeElement: active, querySelector: (s: string) => (sheet && s === ".backdrop" ? {} : null) }) as any;

describe("isBusy", () => {
  it("is busy while typing, in a sheet, in recall or on the share screen", () => {
    expect(isBusy(doc({ tagName: "TEXTAREA", value: "half a note" }), "/reels/3")).toBe(true);
    expect(isBusy(doc(null, true), "/")).toBe(true);
    expect(isBusy(doc(null), "/recall")).toBe(true);
    expect(isBusy(doc(null), "/share")).toBe(true);
  });
  it("is free when idle on a normal page, even with an empty focused input", () => {
    expect(isBusy(doc(null), "/")).toBe(false);
    expect(isBusy(doc({ tagName: "INPUT", value: "" }), "/search")).toBe(false);
    expect(isTyping(doc({ tagName: "INPUT", value: "q" }))).toBe(true);
  });
});

describe("updatePolicy", () => {
  function env(o: Partial<{ hidden: boolean; typing: boolean; busy: boolean }> = {}) {
    const s = { hidden: false, typing: false, busy: false, ...o, applied: 0 };
    const p = updatePolicy({ hidden: () => s.hidden, typing: () => s.typing, busy: () => s.busy, apply: () => { s.applied++; } });
    return { s, p };
  }
  it("doesn't yank the page away while the user is looking at it", () => {
    const { s, p } = env();
    p.ready();
    expect(s.applied).toBe(0);
    expect(p.waiting).toBe(true);
  });
  it("applies on the next in-app navigation", () => {
    const { s, p } = env();
    p.navigated();
    expect(s.applied).toBe(0); // nothing waiting yet
    p.ready();
    p.navigated();
    expect(s.applied).toBe(1);
    p.navigated();
    expect(s.applied).toBe(1); // only once
  });
  it("waits while busy (recall, share, an open sheet) on navigation", () => {
    const { s, p } = env({ busy: true });
    p.ready(); p.navigated();
    expect(s.applied).toBe(0);
    s.busy = false; p.navigated();
    expect(s.applied).toBe(1);
  });
  it("applies when the app is hidden — but never with unsent typed text", () => {
    const { s, p } = env();
    p.ready();
    s.typing = true; s.hidden = true; p.hidden();
    expect(s.applied).toBe(0);
    s.typing = false; p.hidden();
    expect(s.applied).toBe(1);
  });
  it("applies straight away if the update lands while the app is in the background", () => {
    const { s, p } = env({ hidden: true });
    p.ready();
    expect(s.applied).toBe(1);
  });
});

describe("keepFresh", () => {
  afterEach(() => { vi.unstubAllGlobals(); registerSW.mockReset(); });

  function stubBrowser() {
    const listeners: Record<string, ((e?: any) => void)[]> = {};
    const on = (k: string) => (type: string, fn: any) => { (listeners[`${k}:${type}`] ||= []).push(fn); };
    const fire = (k: string) => listeners[k]?.forEach((f) => f());
    const document = { visibilityState: "visible", activeElement: null, querySelector: () => null, addEventListener: on("doc") };
    const location = { pathname: "/", reload: vi.fn() };
    const navigation = { addEventListener: on("nav") };
    vi.stubGlobal("navigator", { onLine: true, serviceWorker: { controller: {}, addEventListener: on("sw") } });
    vi.stubGlobal("document", document);
    vi.stubGlobal("location", location);
    vi.stubGlobal("navigation", navigation);
    vi.stubGlobal("addEventListener", on("win"));
    return { fire, document, location };
  }

  it("registers via vite-plugin-pwa and checks for updates when the app comes back", () => {
    const b = stubBrowser();
    const reg = { update: vi.fn(() => Promise.resolve()) };
    registerSW.mockImplementation((o: any) => { o.onRegisteredSW("/sw.js", reg); return vi.fn(); });
    keepFresh();
    expect(registerSW).toHaveBeenCalledWith(expect.objectContaining({ immediate: true }));
    b.fire("doc:visibilitychange");
    expect(reg.update).toHaveBeenCalledTimes(1);
  });

  it("applies a waiting update via SKIP_WAITING on the next navigation, then reloads when it takes over", () => {
    const b = stubBrowser();
    const updateSW = vi.fn();
    let opts: any;
    registerSW.mockImplementation((o: any) => { opts = o; return updateSW; });
    keepFresh();
    opts.onNeedRefresh();
    expect(updateSW).not.toHaveBeenCalled();
    b.location.pathname = "/search";
    b.fire("nav:currententrychange");
    expect(updateSW).toHaveBeenCalledWith(true);
    b.fire("sw:controllerchange");
    expect(b.location.reload).toHaveBeenCalled();
  });

  it("an update applied elsewhere reloads only at a safe moment", () => {
    const b = stubBrowser();
    registerSW.mockImplementation(() => vi.fn());
    keepFresh();
    (b.document as any).activeElement = { tagName: "TEXTAREA", value: "half a note" };
    b.fire("sw:controllerchange");
    b.document.visibilityState = "hidden";
    b.fire("doc:visibilitychange");
    expect(b.location.reload).not.toHaveBeenCalled(); // typing: keep their text
    (b.document as any).activeElement = null;
    b.fire("doc:visibilitychange");
    expect(b.location.reload).toHaveBeenCalledTimes(1);
  });
});
