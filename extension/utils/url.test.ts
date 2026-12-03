import { describe, expect, it } from "vitest";
import { displayUrl, isSaveable, itemUrl, normalizeServer, originPattern } from "./url";

describe("normalizeServer", () => {
  it.each([
    ["https://reels.example.com", "https://reels.example.com"],
    ["  https://reels.example.com/  ", "https://reels.example.com"],
    ["reels.example.com", "https://reels.example.com"],
    ["reels.example.com/settings?x=1#y", "https://reels.example.com"],
    ["HTTPS://Reels.Example.com", "https://reels.example.com"],
    ["localhost:47613", "http://localhost:47613"],
    ["127.0.0.1:47613/", "http://127.0.0.1:47613"],
    ["192.168.1.20:47613", "http://192.168.1.20:47613"],
    ["mac-mini.local:47613", "http://mac-mini.local:47613"],
    ["http://localhost:47613/reels/4", "http://localhost:47613"],
    ["https://example.com:443", "https://example.com"],
  ])("%s → %s", (input, out) => expect(normalizeServer(input)).toBe(out));

  it.each(["", "   ", "ftp://example.com", "chrome://extensions", "http://"])("rejects %j", (input) => {
    expect(() => normalizeServer(input)).toThrow();
  });
});

describe("originPattern", () => {
  it("drops the port (Firefox rejects ports in match patterns)", () => {
    expect(originPattern("http://localhost:47613")).toBe("http://localhost/*");
    expect(originPattern("https://reels.example.com")).toBe("https://reels.example.com/*");
  });
});

describe("helpers", () => {
  it("builds item links", () => expect(itemUrl("https://r.example.com", 42)).toBe("https://r.example.com/reels/42"));
  it("only saves web pages", () => {
    expect(isSaveable("https://x.com/a/status/1")).toBe(true);
    expect(isSaveable("chrome://newtab/")).toBe(false);
    expect(isSaveable("about:blank")).toBe(false);
    expect(isSaveable(undefined)).toBe(false);
  });
  it("shows a short url", () => {
    expect(displayUrl("https://www.example.com/a/b/?utm=1")).toBe("example.com/a/b");
    expect(displayUrl("https://example.com/")).toBe("example.com");
  });
});
