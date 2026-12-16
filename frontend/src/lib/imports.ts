/**
 * Bulk import (docs/importing.md): types, the API (backend/app/api/imports.py) and the pure helpers the Import page
 * uses to word a preview, an estimate and a progress line.
 */
import { req } from "./api";
import { kindLabel } from "./share";

export type KindCounts = { new: number; have: number; server: number; examples: string[] };
export type Estimate = {
  saves: number; full: number; without_research: number; quick: number; per_save: number;
  research_mode: "auto" | "manual" | "off"; research_daily_limit: number;
};
export type ImportPreview = {
  id: number; status: "draft"; source: string; source_label: string; filename: string | null;
  links: number; found: number; new: number; have: number; server: number; truncated: boolean;
  by_kind: Record<string, KindCounts>;
  skipped: { unsupported?: number; profiles?: number; private?: number; turned_off?: number; repeats?: number; turned_off_kinds?: Record<string, number> };
  cap: number; over_cap: number; estimate: Estimate;
};
export type ImportStatus = "running" | "paused" | "cancelled" | "done";
export type ImportProgress = {
  id: number; status: ImportStatus; source: string; source_label: string; filename: string | null; mode: "full" | "quick";
  vault_ids: number[]; created_at: string | null; started_at: string | null;
  imported: number; ready: number; waiting: number; processing: number; failed: number; quick_ready: number;
  added: number; already: number; over_cap: number; cancelled: number;
};

const json = (b: unknown) => JSON.stringify(b);

export const importsApi = {
  preview: (input: { text?: string; file?: File | null }) => {
    const fd = new FormData();
    if (input.text?.trim()) fd.append("text", input.text);
    if (input.file) fd.append("file", input.file);
    return req<ImportPreview>("/api/imports/preview", { method: "POST", body: fd });
  },
  start: (id: number, body: { kinds?: string[]; vaults?: number[]; mode: "full" | "quick" }) =>
    req<ImportProgress>(`/api/imports/${id}/start`, { method: "POST", body: json(body) }),
  list: () => req<{ imports: ImportProgress[]; cap: number; max_upload_mb: number }>("/api/imports"),
  pause: (id: number) => req<ImportProgress>(`/api/imports/${id}/pause`, { method: "POST" }),
  resume: (id: number) => req<ImportProgress>(`/api/imports/${id}/resume`, { method: "POST" }),
  cancel: (id: number) => req<ImportProgress>(`/api/imports/${id}/cancel`, { method: "POST" }),
  understand: (id: number) => req<ImportProgress & { queued: number }>(`/api/imports/${id}/understand`, { method: "POST" }),
  understandItem: (reelId: number) => req<{ id: number; status: string }>(`/api/imports/items/${reelId}/understand`, { method: "POST" }),
};

/** What a file input should offer. */
export const IMPORT_ACCEPT = ".html,.htm,.json,.csv,.tsv,.txt,.zip,text/html,application/json,text/csv,text/plain,application/zip";

const n = (x: number) => x.toLocaleString("en-US");
const plural = (x: number, one: string, many = `${one}s`) => `${n(x)} ${x === 1 ? one : many}`;

/** "Instagram 300 · YouTube 60 · Web 52": new links per kind, biggest first. */
export function kindBreakdown(byKind: Record<string, KindCounts>, field: "new" | "have" = "new"): string {
  return Object.entries(byKind).filter(([, c]) => c[field] > 0).sort((a, b) => b[1][field] - a[1][field])
    .map(([k, c]) => `${kindLabel(k)} ${n(c[field])}`).join(" · ");
}

/** "Found 412 links: 380 new, 32 already saved". */
export function previewHeadline(p: Pick<ImportPreview, "links" | "new" | "have" | "server">): string {
  if (p.links === 0) return "No links we can save in that";
  const parts = [`${n(p.new)} new`];
  if (p.have) parts.push(`${n(p.have)} already saved`);
  if (p.server) parts.push(`${n(p.server)} already on this server`);
  return `Found ${plural(p.links, "link")}: ${parts.join(", ")}`;
}

/** Why some links were left out, in one line (empty when nothing was). */
export function skippedLine(s: ImportPreview["skipped"]): string {
  const out: string[] = [];
  if (s.repeats) out.push(`${plural(s.repeats, "repeat")}`);
  if (s.profiles) out.push(`${plural(s.profiles, "profile or channel link", "profile or channel links")} (follow those instead)`);
  if (s.private) out.push(`${plural(s.private, "local-network link")}`);
  if (s.turned_off) out.push(`${n(s.turned_off)} from sources turned off in Settings`);
  if (s.unsupported) out.push(`${plural(s.unsupported, "link")} Scrollback can't open`);
  return out.length ? `Left out: ${out.join(", ")}.` : "";
}

/** Rounded the way people say it: 4,123 → "~4,100", 87 → "~90", 7 → "7". */
export function about(x: number): string {
  if (x < 10) return n(x);
  const step = x >= 1000 ? 100 : 10;
  return `~${n(Math.round(x / step) * step)}`;
}

/** The honest cost line for a full import, before anything is queued. */
export function estimateLine(e: Estimate): string {
  if (!e.saves) return "Nothing new to process.";
  const head = `${about(e.full)} AI calls (about ${e.per_save} per save)`;
  if (e.research_mode === "auto" && e.full > e.without_research) {
    return `${head}. With Deeper research set to manual: ${about(e.without_research)}.`;
  }
  return `${head}.`;
}

/** "312 imported · 40 ready · 272 waiting" (+ processing / failed when there are any). */
export function progressLine(p: Pick<ImportProgress, "imported" | "ready" | "waiting" | "processing" | "failed">): string {
  const parts = [`${n(p.imported)} imported`, `${n(p.ready)} ready`];
  if (p.processing) parts.push(`${n(p.processing)} in progress`);
  parts.push(`${n(p.waiting)} waiting`);
  if (p.failed) parts.push(`${n(p.failed)} failed`);
  return parts.join(" · ");
}

/** 0–100: how much of the import is finished (ready or failed). */
export function progressPercent(p: Pick<ImportProgress, "imported" | "ready" | "failed">): number {
  return p.imported ? Math.round(((p.ready + p.failed) / p.imported) * 100) : 100;
}

export const STATUS_LABEL: Record<ImportStatus, string> = { running: "Importing", paused: "Paused", cancelled: "Cancelled", done: "Done" };

/** Still moving: worth polling. */
export const isActive = (p: Pick<ImportProgress, "status" | "waiting" | "processing">) =>
  p.status === "running" && p.waiting + p.processing > 0;
