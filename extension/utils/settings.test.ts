import { beforeEach, describe, expect, it, vi } from "vitest";
import { fakeBrowser } from "wxt/testing/fake-browser";
import { ScrollbackError, type Client } from "./api";
import { lastVaultsItem, loadVaults, readyClient, rememberedVaults, rememberVaults, settingsItem } from "./settings";

describe("readyClient", () => {
  beforeEach(() => fakeBrowser.reset());

  it("asks to connect when nothing is configured", async () => {
    await expect(readyClient()).rejects.toMatchObject({ code: "not_configured" });
  });

  it("stores settings in storage.local", async () => {
    await settingsItem.setValue({ server: "http://localhost:47613", token: "t" });
    expect(await fakeBrowser.storage.local.get("settings")).toEqual({ settings: { server: "http://localhost:47613", token: "t" } });
  });
});

const vaultsMe = {
  ok: true, user: { id: 2, name: "Ana" }, personal_vault_id: 10,
  vaults: [{ id: 10, name: "Ana", kind: "personal", role: "owner" }, { id: 20, name: "Crew", kind: "shared", role: "editor" },
    { id: 30, name: "Viewing", kind: "shared", role: "viewer" }],
};
const fakeClient = (me: () => Promise<unknown>) => ({ me: vi.fn(me) }) as unknown as Client;

describe("vaults in storage", () => {
  beforeEach(async () => {
    fakeBrowser.reset();
    await settingsItem.setValue({ server: "https://r.example.com", token: "sbp_x" });
  });

  it("loadVaults is null for an old server or a failing /api/me, but rethrows a wrong token", async () => {
    expect(await loadVaults(fakeClient(async () => ({ ok: true })))).toBeNull();
    expect(await loadVaults(fakeClient(async () => { throw new ScrollbackError("server", "boom", 500); }))).toBeNull();
    await expect(loadVaults(fakeClient(async () => { throw new ScrollbackError("unauthorized", "no", 401); })))
      .rejects.toMatchObject({ code: "unauthorized" });
  });

  it("remembers the last-used vaults per server and user, and reuses the editable ones", async () => {
    const c = fakeClient(async () => vaultsMe);
    expect(await rememberedVaults(c)).toEqual([10]);
    await rememberVaults(await loadVaults(c), [20, 30]);
    expect(await lastVaultsItem.getValue()).toEqual({ server: "https://r.example.com", userId: 2, ids: [20, 30] });
    expect(await rememberedVaults(c)).toEqual([20]);
  });

  it("sends no vaults to an old server", async () => {
    expect(await rememberedVaults(fakeClient(async () => ({ ok: true })))).toBeUndefined();
    expect(await rememberedVaults(fakeClient(async () => { throw new ScrollbackError("unauthorized", "no", 401); }))).toBeUndefined();
  });
});
