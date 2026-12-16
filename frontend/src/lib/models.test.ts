import { describe, expect, it } from "vitest";
import { etaText, modelCopy, modelPercent, modelsPending, sizeText, type ModelStatus } from "./models";

const status = (over: Partial<ModelStatus> = {}): ModelStatus => ({
  state: "downloading", total_bytes: 6.0e9, done_bytes: 2.1e9, eta_s: 360, current: "Speech recognition", models: [], ...over,
});

describe("model download copy", () => {
  it("says how much and how long", () => {
    expect(modelCopy(status())).toEqual({ title: "Getting ready", line: "Downloading models: 2.1 / 6.0 GB, ~6 min left" });
    expect(modelCopy(status({ eta_s: null }))!.line).toBe("Downloading models: 2.1 / 6.0 GB");
    expect(modelPercent(status())).toBe(35);
  });

  it("is quiet once ready, or when an older worker reports nothing", () => {
    expect(modelCopy(status({ state: "ready" }))).toBeNull();
    expect(modelCopy(null)).toBeNull();
    expect(modelsPending(undefined)).toBe(false);
    expect(modelsPending(status({ done_bytes: 6.0e9 }))).toBe(false); // a restart re-checking what's on disk
  });

  it("is honest when the download stopped", () => {
    expect(modelCopy(status({ state: "paused" }), "your Mac")!.line).toContain("when the worker on your Mac is running");
    expect(modelCopy(status({ state: "failed", retry_at: 1 }))!.line).toContain("Trying again in a few minutes");
  });

  it("formats sizes and times", () => {
    expect(sizeText(5e8, 9e8)).toBe("500 / 900 MB");
    expect(etaText(30)).toBe("under a minute left");
    expect(etaText(3600 + 600)).toBe("~1 h 10 min left");
    expect(etaText(7200)).toBe("~2 h left");
    expect(etaText(null)).toBeNull();
  });
});
