import { describe, expect, it } from "vitest";
import { normalizeToken, tokenKind } from "./token";

describe("normalizeToken", () => {
  it.each([
    ["  sbp_abc123  ", "sbp_abc123"],
    ["Bearer sbp_abc123", "sbp_abc123"],
    ["bearer   sbp_abc123", "sbp_abc123"],
    ["Authorization: Bearer sbp_abc123", "sbp_abc123"],
    ['"sbp_abc123"', "sbp_abc123"],
    ["sbp_abc\n123", "sbp_abc123"],
    ["my-access-code", "my-access-code"],
    ["", ""],
    ["   ", ""],
  ])("%j → %j", (input, out) => {
    expect(normalizeToken(input)).toBe(out);
  });

  it("keeps a code that merely starts with the letters 'bearer'", () => {
    expect(normalizeToken("bearercode")).toBe("bearercode");
  });
});

describe("tokenKind", () => {
  it("recognises personal access tokens", () => {
    expect(tokenKind("sbp_abc123")).toBe("personal");
    expect(tokenKind("Bearer sbp_abc123")).toBe("personal");
  });

  it("treats anything else as the owner's access code", () => {
    expect(tokenKind("demo-token-not-secret")).toBe("access-code");
    expect(tokenKind("SBP_upper")).toBe("access-code");
  });

  it("is empty for blank input", () => {
    expect(tokenKind("")).toBe("empty");
    expect(tokenKind("  Bearer  ")).toBe("empty");
  });
});
