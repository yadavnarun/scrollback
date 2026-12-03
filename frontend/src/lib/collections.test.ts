import { describe, expect, it } from "vitest";
import { toggled } from "./collections";

describe("toggled", () => {
  const cur = [{ id: 1, name: "DIY", source: "user" as const }, { id: 2, name: "Learn", source: "ai" as const }];
  it("adds, removes, and confirms a suggestion by tapping it", () => {
    expect(toggled(cur, 3)).toEqual([1, 3]);
    expect(toggled(cur, 1)).toEqual([]);
    expect(toggled(cur, 2)).toEqual([1, 2]);
    expect(toggled([{ id: 5, name: "DIY", source: "auto" }], 5)).toEqual([]);  // undo an auto-filing
  });
});
