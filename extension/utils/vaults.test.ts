import { describe, expect, it } from "vitest";
import {
  defaultSelection, editableVaults, joinNames, showPicker, toggleVault, vaultContext, vaultLabel, vaultNames,
  vaultsForRequest, type Me, type VaultSummary,
} from "./vaults";

const SERVER = "https://r.example.com";
const v = (id: number, name: string, kind: "personal" | "shared", role: VaultSummary["role"]): VaultSummary =>
  ({ id, name, kind, role, item_count: 0, member_count: 1 });

const me: Me = {
  ok: true, user: { id: 2, name: "Ana" }, personal_vault_id: 10, auth: "token",
  vaults: [v(30, "Zeta club", "shared", "editor"), v(10, "Ana's vault", "personal", "owner"),
    v(20, "Startup crew", "shared", "owner"), v(40, "Read-only", "shared", "viewer")],
};
const ctx = vaultContext(me)!;
const onlyPersonal = vaultContext({ ok: true, user: { id: 2, name: "Ana" }, personal_vault_id: 10,
  vaults: [v(10, "Ana's vault", "personal", "owner"), v(40, "Read-only", "shared", "viewer")] });

describe("vaultContext", () => {
  it("is null for a server without vaults (GET /api/me → {ok: true})", () => {
    expect(vaultContext({ ok: true })).toBeNull();
    expect(vaultContext(null)).toBeNull();
  });

  it("falls back to the personal-kind vault when personal_vault_id is missing", () => {
    expect(vaultContext({ ok: true, vaults: [v(5, "x", "personal", "owner")] })!.personalId).toBe(5);
  });
});

describe("editableVaults / showPicker", () => {
  it("keeps owner/editor vaults, personal first then by name", () => {
    expect(editableVaults(ctx).map((x) => x.id)).toEqual([10, 20, 30]);
  });

  it("labels the personal vault 'Personal'", () => {
    expect(editableVaults(ctx).map(vaultLabel)).toEqual(["Personal", "Startup crew", "Zeta club"]);
  });

  it("hides the picker with only the personal vault (view-only vaults don't count) or an old server", () => {
    expect(showPicker(ctx)).toBe(true);
    expect(showPicker(onlyPersonal)).toBe(false);
    expect(showPicker(null)).toBe(false);
  });
});

describe("defaultSelection", () => {
  it("defaults to the personal vault", () => {
    expect(defaultSelection(ctx, null, SERVER)).toEqual([10]);
  });

  it("restores the last-used set, dropping vaults that are gone or view-only", () => {
    expect(defaultSelection(ctx, { server: SERVER, userId: 2, ids: [30, 99, 40, 20] }, SERVER)).toEqual([20, 30]);
  });

  it("falls back to personal when nothing from the last set is still editable", () => {
    expect(defaultSelection(ctx, { server: SERVER, userId: 2, ids: [40, 99] }, SERVER)).toEqual([10]);
  });

  it("ignores a last-used set from another server or user", () => {
    expect(defaultSelection(ctx, { server: "https://other.example", userId: 2, ids: [20] }, SERVER)).toEqual([10]);
    expect(defaultSelection(ctx, { server: SERVER, userId: 3, ids: [20] }, SERVER)).toEqual([10]);
  });

  it("is empty for an old server", () => {
    expect(defaultSelection(null, { server: SERVER, userId: null, ids: [1] }, SERVER)).toEqual([]);
  });
});

describe("toggleVault", () => {
  it("adds and removes, keeping picker order", () => {
    expect(toggleVault([10], 30, ctx)).toEqual([10, 30]);
    expect(toggleVault([30], 10, ctx)).toEqual([10, 30]);
    expect(toggleVault([10, 30], 10, ctx)).toEqual([30]);
    expect(toggleVault([10], 10, ctx)).toEqual([]);
  });
});

describe("vaultsForRequest", () => {
  it("sends the picked editable vaults", () => {
    expect(vaultsForRequest(ctx, [10, 20])).toEqual([10, 20]);
    expect(vaultsForRequest(ctx, [20, 40])).toEqual([20]);
  });

  it("leaves the field out without a picker or without a selection", () => {
    expect(vaultsForRequest(null, [10])).toBeUndefined();
    expect(vaultsForRequest(onlyPersonal, [10])).toBeUndefined();
    expect(vaultsForRequest(ctx, [])).toBeUndefined();
  });
});

describe("vaultNames / joinNames", () => {
  it("names the vaults a save went to", () => {
    expect(vaultNames(ctx, [20, 10, 40])).toEqual(["Personal", "Read-only", "Startup crew"]);
    expect(vaultNames(ctx, [999])).toEqual([]);
    expect(vaultNames(null, [10])).toEqual([]);
  });

  it("joins for a sentence", () => {
    expect(joinNames([])).toBe("");
    expect(joinNames(["Personal"])).toBe("Personal");
    expect(joinNames(["Personal", "Crew"])).toBe("Personal and Crew");
    expect(joinNames(["A", "B", "C"])).toBe("A, B and C");
  });
});
