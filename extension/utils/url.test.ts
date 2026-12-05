import { describe, expect, it } from "vitest";
import { displayUrl, fileName, fileTypeLabel, fileTypeOf, isSaveable, itemUrl, normalizeServer, originPattern, saveTarget } from "./url";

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

describe("documents and audio", () => {
  it("labels file links by extension", () => {
    expect(fileTypeOf("https://arxiv.org/pdf/2401.00001v2.pdf")).toBe("PDF");
    expect(fileTypeOf("https://x.org/a/Report.DOCX?dl=1")).toBe("DOCX");
    expect(fileTypeOf("https://pod.example/ep1.mp3#t=10")).toBe("MP3");
    expect(fileTypeOf("https://example.com/notes.md")).toBe("MD");
    expect(fileTypeOf("https://example.com/blog/post")).toBeNull();
    expect(fileTypeOf("https://example.com/page.html")).toBeNull();
    expect(fileTypeOf("not a url")).toBeNull();
    expect(fileTypeLabel("https://x.org/a.pdf")).toBe("PDF document");
    expect(fileTypeLabel("https://x.org/a.m4a")).toBe("M4A audio");
    expect(fileTypeLabel("https://x.org/")).toBeNull();
  });
  it("names the file", () => {
    expect(fileName("https://x.org/files/Annual%20Report.pdf")).toBe("Annual Report.pdf");
    expect(fileName("https://x.org/")).toBeNull();
  });
  it("unwraps extension PDF viewers to the file", () => {
    expect(saveTarget("chrome-extension://abc/pdfjs/web/viewer.html?file=https%3A%2F%2Fx.org%2Fa.pdf")).toBe("https://x.org/a.pdf");
    expect(saveTarget("moz-extension://abc/viewer.html?src=https://x.org/b.pdf#page=2")).toBe("https://x.org/b.pdf");
    expect(saveTarget("chrome-extension://abc/index.html?file=file:///Users/me/a.pdf")).toBe("chrome-extension://abc/index.html?file=file:///Users/me/a.pdf");
    expect(saveTarget("https://x.org/a.pdf")).toBe("https://x.org/a.pdf");
    expect(saveTarget("chrome://newtab/")).toBe("chrome://newtab/");
    expect(saveTarget(undefined)).toBeUndefined();
  });
});
