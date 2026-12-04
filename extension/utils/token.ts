/** Pure helpers for the access token field (no browser APIs) — unit-tested in token.test.ts. */

/** Personal access tokens are created in Scrollback → Settings → Account and start with this prefix. */
export const PERSONAL_TOKEN_PREFIX = "sbp_";

export type TokenKind = "personal" | "access-code" | "empty";

/**
 * Clean up a pasted token: surrounding whitespace and quotes, a leading "Bearer " (people copy whole headers), and any
 * whitespace inside (line breaks from wrapped copies). Tokens and access codes never contain spaces.
 */
export function normalizeToken(input: string): string {
  let t = (input ?? "").trim();
  t = t.replace(/^authorization\s*:\s*/i, "");
  t = t.replace(/^bearer(\s+|$)/i, "");
  t = t.replace(/^(["'`])(.*)\1$/s, "$2");
  return t.replace(/\s+/g, "");
}

/** What kind of credential this is: a personal access token (`sbp_…`), the owner's access code (APP_TOKEN), or nothing. */
export function tokenKind(value: string): TokenKind {
  const t = normalizeToken(value);
  if (!t) return "empty";
  return t.startsWith(PERSONAL_TOKEN_PREFIX) ? "personal" : "access-code";
}
