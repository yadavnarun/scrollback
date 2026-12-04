import { describe, expect, it } from "vitest";
import {
  atLeast, defaultVaults, editableVaults, expiresIn, initials, joinToken, listNames, maskedToken, nameId, savedToMessage, scopeName,
  togglePick, vaultHue, deviceName, type VaultSummary,
} from "./vaults";

const v = (id: number, kind: "personal" | "shared", role: VaultSummary["role"], name = kind === "personal" ? "Personal" : `V${id}`): VaultSummary =>
  ({ id, name, kind, role, context: null, created_by: 1, created_at: null, item_count: 0, member_count: 1 });
const vaults = [v(1, "personal", "owner"), v(4, "shared", "editor", "Startup crew"), v(6, "shared", "viewer", "Family"), v(7, "shared", "owner", "Thesis")];

describe("roles", () => {
  it("ranks owner > editor > viewer", () => {
    expect(atLeast("owner", "editor")).toBe(true);
    expect(atLeast("viewer", "editor")).toBe(false);
    expect(atLeast(null, "viewer")).toBe(false);
  });
  it("lists the vaults you can save into, personal first", () => {
    expect(editableVaults([vaults[3], vaults[2], vaults[0], vaults[1]]).map((x) => x.id)).toEqual([1, 7, 4]);
  });
});

describe("defaultVaults (the vault picker)", () => {
  it("uses the shared vault you're looking at when you can add to it", () => {
    expect(defaultVaults(vaults, { scope: "vault:4", last: [1, 7] })).toEqual([4]);
  });
  it("ignores a scope you can only view, and the personal scope", () => {
    expect(defaultVaults(vaults, { scope: "vault:6", last: [7] })).toEqual([7]);
    expect(defaultVaults(vaults, { scope: "personal", last: [1, 4] })).toEqual([1, 4]);
  });
  it("remembers the last set, minus vaults you left or only view", () => {
    expect(defaultVaults(vaults, { last: [4, 6, 99, 4] })).toEqual([4]);
  });
  it("falls back to the personal vault", () => {
    expect(defaultVaults(vaults, { last: [] , personalId: 1 })).toEqual([1]);
    expect(defaultVaults(vaults, {})).toEqual([1]);
    expect(defaultVaults([], {})).toEqual([]);
  });
});

describe("togglePick", () => {
  it("adds and removes, but never empties the set", () => {
    expect(togglePick([1], 4)).toEqual([1, 4]);
    expect(togglePick([1, 4], 1)).toEqual([4]);
    const one = [4];
    expect(togglePick(one, 4)).toBe(one);
  });
});

describe("words", () => {
  it("joins names", () => {
    expect(listNames([])).toBe("");
    expect(listNames(["Personal"])).toBe("Personal");
    expect(listNames(["Personal", "Startup crew", "Family"])).toBe("Personal, Startup crew and Family");
  });
  it("says where a save went", () => {
    expect(savedToMessage([1], vaults, {})).toBe("Saved");
    expect(savedToMessage([1, 4], vaults, {})).toBe("Saved to Personal and Startup crew");
    expect(savedToMessage([4], vaults, { duplicate: true, added_to: [4] })).toBe("Already in your library — added to Startup crew");
    expect(savedToMessage([1], vaults, { duplicate: true, added_to: [] })).toBe("Already in your library — here it is");
  });
  it("names a conversation's scope", () => {
    expect(scopeName(null, vaults)).toBe("Everything");
    expect(scopeName("vault:4", vaults)).toBe("Startup crew");
    expect(scopeName("vault:99", vaults)).toBe("A vault you left");
  });
  it("makes initials", () => {
    expect(initials("Sam Lee")).toBe("SL");
    expect(initials("  sam  ")).toBe("S");
    expect(initials("Ana María de la Cruz")).toBe("AC");
    expect(initials("")).toBe("?");
  });
});

describe("identity", () => {
  it("gives shared vaults a stable hue and the personal vault ink", () => {
    expect(vaultHue({ id: 1, kind: "personal" })).toBe("ink");
    expect(vaultHue({ id: 4, kind: "shared" })).toBe(vaultHue({ id: 4, kind: "shared" }));
    expect(vaultHue({ id: 2, kind: "shared" })).not.toBe(vaultHue({ id: 3, kind: "shared" }));
    expect(nameId("Owner")).toBe(nameId("Owner"));
  });
});

describe("links and tokens", () => {
  it("finds the token in a pasted invite link", () => {
    expect(joinToken("https://sb.example/join/AbCdEfGhIjKlMnOpQrStUv_-12")).toBe("AbCdEfGhIjKlMnOpQrStUv_-12");
    expect(joinToken("Join me: http://localhost:47699/join/abcdefghijklmnopqrstuvwxyz ok")).toBe("abcdefghijklmnopqrstuvwxyz");
    expect(joinToken("demo-token-not-secret")).toBeNull();
  });
  it("masks a token prefix", () => {
    expect(maskedToken("sbp_AbCdEf")).toBe("sbp_AbCdEf••••");
  });
  it("says when a link expires", () => {
    const now = Date.parse("2026-12-05T10:00:00Z");
    expect(expiresIn("2026-12-05T10:14:00Z", now)).toBe("in 14 min");
    expect(expiresIn("2026-12-05T13:00:00Z", now)).toBe("in 3 hours");
    expect(expiresIn("2026-12-08T10:00:00Z", now)).toBe("in 3 days");
    expect(expiresIn("2026-12-05T09:00:00Z", now)).toBe("expired");
  });
  it("names the device", () => {
    expect(deviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605 Version/17.0 Mobile/15E148 Safari/604.1")).toBe("Safari on iPhone");
    expect(deviceName("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36")).toBe("Chrome on Mac");
  });
});
