import { beforeEach, describe, expect, it } from "vitest";
import { fakeBrowser } from "wxt/testing/fake-browser";
import { readyClient, settingsItem } from "./settings";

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
