import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { ModelStatus } from "../lib/models";
import { ModelProgress } from "./getting-ready";

const status = (over: Partial<ModelStatus> = {}): ModelStatus => ({
  state: "downloading", total_bytes: 6.0e9, done_bytes: 2.1e9, eta_s: 360, current: "Speech recognition", models: [], ...over,
});

describe("ModelProgress", () => {
  it("shows the download with size, time left and the note", () => {
    const html = renderToStaticMarkup(<ModelProgress status={status()} note="Only on the first run." />);
    expect(html).toContain("Getting ready");
    expect(html).toContain("Downloading models: 2.1 / 6.0 GB, ~6 min left");
    expect(html).toContain("Only on the first run.");
    expect(html).toContain('role="status"');
  });

  it("renders nothing once the models are in", () => {
    expect(renderToStaticMarkup(<ModelProgress status={status({ state: "ready" })} />)).toBe("");
    expect(renderToStaticMarkup(<ModelProgress status={null} />)).toBe("");
  });
});
