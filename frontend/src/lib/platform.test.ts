import { describe, expect, it } from "vitest";
import { currentPlatform, detectPlatform, platformOverride, promptInstall } from "./platform";

const UA = {
  androidChrome: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
  samsung: "Mozilla/5.0 (Linux; Android 14; SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/27.0 Chrome/125.0.0.0 Mobile Safari/537.36",
  edgeAndroid: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 EdgA/131.0.0.0",
  firefoxAndroid: "Mozilla/5.0 (Android 14; Mobile; rv:133.0) Gecko/133.0 Firefox/133.0",
  iphoneSafari: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1",
  iphoneChrome: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0.6778.73 Mobile/15E148 Safari/604.1",
  iphoneFirefox: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/133.0 Mobile/15E148 Safari/605.1.15",
  ipadDesktopMode: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
  macSafari: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
  macChrome: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
  winEdge: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
  linuxFirefox: "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
};

describe("detectPlatform", () => {
  it.each([
    ["androidChrome", "android", "android", "chrome"],
    ["samsung", "android", "android", "samsung"],
    ["edgeAndroid", "android", "android", "edge"],
    ["firefoxAndroid", "firefox-android", "android", "firefox"],
    ["iphoneSafari", "ios", "ios", "safari"],
    ["iphoneChrome", "ios", "ios", "chrome"],
    ["iphoneFirefox", "ios", "ios", "firefox"],
    ["macSafari", "desktop", "mac", "safari"],
    ["macChrome", "desktop", "mac", "chrome"],
    ["winEdge", "desktop", "windows", "edge"],
    ["linuxFirefox", "desktop", "linux", "firefox"],
  ] as const)("%s → %s", (name, key, os, browser) => {
    const p = detectPlatform(UA[name]);
    expect(p).toMatchObject({ key, os, browser });
    expect(p.mobile).toBe(key !== "desktop");
  });

  it("spots an iPad posing as a Mac by its touch points", () => {
    expect(detectPlatform(UA.ipadDesktopMode, { maxTouchPoints: 5 }).key).toBe("ios");
    expect(detectPlatform(UA.ipadDesktopMode, { maxTouchPoints: 0 }).key).toBe("desktop");
  });

  it("falls back to desktop for an empty UA", () => {
    expect(detectPlatform("").key).toBe("desktop");
  });
});

describe("platform override", () => {
  it("accepts the four keys and ignores anything else", () => {
    expect(platformOverride("?platform=ios")).toBe("ios");
    expect(platformOverride("?x=1&platform=firefox-android")).toBe("firefox-android");
    expect(platformOverride("?platform=windows")).toBeNull();
    expect(platformOverride("")).toBeNull();
  });

  it("currentPlatform honours it", () => {
    expect(currentPlatform("?platform=android")).toMatchObject({ key: "android", os: "android", overridden: true });
  });
});

describe("install prompt", () => {
  it("is unavailable until the browser offers it", async () => {
    expect(await promptInstall()).toBe("unavailable");
  });
});
