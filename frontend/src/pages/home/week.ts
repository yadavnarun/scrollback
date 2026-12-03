/** Shared by Today and the lazily loaded Digest page (kept here so Today doesn't pull the Digest chunk in). */
export const SEEN_DIGEST = "rm.seenDigest";

/** "30 Nov – 6 Dec" for a week starting on `start` (YYYY-MM-DD). */
export function weekLabel(start: string) {
  const s = new Date(start + "T00:00:00");
  const e = new Date(s); e.setDate(s.getDate() + 6);
  const f = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  return `${f(s)} – ${f(e)}`;
}
