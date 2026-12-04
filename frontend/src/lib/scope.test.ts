import { describe, expect, it } from "vitest";
import {
  getScope, isScopedPath, parseScope, reconcileScope, runInScope, scopedKey, scopedQuery, scopeVaultId, setScope, withScope,
} from "./scope";

describe("parseScope", () => {
  it("accepts all / personal / vault:<id> and falls back to all", () => {
    expect(parseScope("personal")).toBe("personal");
    expect(parseScope(" Vault:12 ")).toBe("vault:12");
    expect(parseScope("vault:0")).toBe("all");
    expect(parseScope("vault:x")).toBe("all");
    expect(parseScope(null)).toBe("all");
    expect(parseScope("everything")).toBe("all");
  });
  it("finds the vault a scope points at", () => {
    expect(scopeVaultId("vault:3")).toBe(3);
    expect(scopeVaultId("personal", 1)).toBe(1);
    expect(scopeVaultId("all", 1)).toBeNull();
  });
});

describe("reconcileScope", () => {
  const vaults = [{ id: 1, kind: "personal" }, { id: 4, kind: "shared" }];
  it("keeps a scope that still makes sense", () => {
    expect(reconcileScope("vault:4", vaults)).toBe("vault:4");
    expect(reconcileScope("personal", vaults)).toBe("personal");
  });
  it("drops a vault you left, and any scope on a one-vault install", () => {
    expect(reconcileScope("vault:9", vaults)).toBe("all");
    expect(reconcileScope("personal", [{ id: 1, kind: "personal" }])).toBe("all");
    expect(reconcileScope("vault:1", vaults)).toBe("personal"); // the personal vault by id
  });
  it("waits while the vaults are unknown", () => {
    expect(reconcileScope("vault:9", undefined)).toBe("vault:9");
  });
});

describe("withScope (requests)", () => {
  it("adds ?scope= to scoped GETs only", () => {
    expect(withScope("/api/reels?limit=6", "vault:3")).toBe("/api/reels?limit=6&scope=vault:3");
    expect(withScope("/api/today", "personal")).toBe("/api/today?scope=personal");
    expect(withScope("/api/topics/7", "vault:3")).toBe("/api/topics/7?scope=vault:3");
    expect(withScope("/api/reels/5/related", "vault:3")).toBe("/api/reels/5/related?scope=vault:3");
  });
  it("leaves unscoped endpoints, writes, 'all' and an explicit scope alone", () => {
    expect(withScope("/api/reels/5", "vault:3")).toBe("/api/reels/5");
    expect(withScope("/api/creators/2", "vault:3")).toBe("/api/creators/2");
    expect(withScope("/api/review/today?limit=5", "vault:3")).toBe("/api/review/today?limit=5"); // Recall is personal
    expect(withScope("/api/reels", "vault:3", "POST")).toBe("/api/reels");
    expect(withScope("/api/stats", "all")).toBe("/api/stats");
    expect(withScope("/api/digests?scope=personal", "vault:3")).toBe("/api/digests?scope=personal");
  });
  it("knows the scoped paths", () => {
    expect(isScopedPath("/api/search")).toBe(true);
    expect(isScopedPath("/api/export.zip")).toBe(true);
    expect(isScopedPath("/api/conversations")).toBe(false);
  });
});

describe("scopedQuery (cache keys)", () => {
  it("appends the scope to scoped roots, so scopes never share a cache entry", () => {
    const a = scopedQuery(["today"], "all");
    const b = scopedQuery(["today"], "vault:2");
    expect(a.key).toEqual(["today", { scope: "all" }]);
    expect(b.key).toEqual(["today", { scope: "vault:2" }]);
    expect(JSON.stringify(a.key)).not.toBe(JSON.stringify(b.key));
    expect(b.scope).toBe("vault:2");
  });
  it("keeps a pinned scope and leaves per-user / per-item keys alone", () => {
    expect(scopedQuery(["topics", { scope: "all" }], "vault:2")).toEqual({ key: ["topics", { scope: "all" }], scope: "all" });
    expect(scopedQuery(["reel", 5], "vault:2")).toEqual({ key: ["reel", 5], scope: null });
    expect(scopedQuery(["conversations"], "vault:2").scope).toBeNull();
    expect(scopedKey(["paged", "home"], "personal")).toEqual(["paged", "home", { scope: "personal" }]);
  });
});

describe("current scope", () => {
  it("is set per device and overridden while a query runs", () => {
    setScope("vault:5");
    expect(getScope()).toBe("vault:5");
    expect(runInScope("personal", () => getScope())).toBe("personal");
    expect(runInScope(null, () => getScope())).toBe("vault:5");
    expect(getScope()).toBe("vault:5");
    setScope("all");
  });
  it("restores the outer scope even when the function throws", () => {
    expect(() => runInScope("vault:1", () => { throw new Error("x"); })).toThrow();
    expect(getScope()).toBe("all");
  });
});
