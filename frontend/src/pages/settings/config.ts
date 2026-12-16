/**
 * Settings › Pipeline: the /api/config contract and the small, pure helpers the schema-driven form is built on
 * (resolve a JSON Schema node, decide which control renders it, diff the draft into a minimal YAML patch).
 */
import { ApiError, req } from "@/lib/api";
import { envFile } from "@/lib/deployment";

export type JsonSchema = {
  type?: string | string[];
  title?: string;
  description?: string;
  default?: unknown;
  enum?: unknown[];
  const?: unknown;
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  minLength?: number;
  items?: JsonSchema;
  properties?: Record<string, JsonSchema>;
  anyOf?: JsonSchema[];
  allOf?: JsonSchema[];
  $ref?: string;
  $defs?: Record<string, JsonSchema>;
  format?: string;
};

export type Origin = { source: "default" | "yaml" | ".env" | "env"; var?: string };
export type StepInfo = {
  name: string; label: string; description: string; builtin: boolean; required: boolean; requires: string[];
  after: string[]; before: string[]; enabled: boolean; skipped_for: string[];
};
export type PromptTemplate = {
  name: string; file: string; customized: boolean; used_by: string; description: string; path: string;
  variables: Record<string, string>;
};
export type Config = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export type ConfigPayload = {
  path: string; exists: boolean; version: string; error: string | null; writable: boolean; sections: string[];
  config: Config; origins: Record<string, Origin>; schema: JsonSchema; steps: StepInfo[]; source_kinds: string[];
  providers: string[]; prompts: { dir: string | null; dir_exists: boolean; templates: PromptTemplate[] };
};

export class ConfigSaveError extends Error {
  constructor(message: string, public errors: string[], public status: number) { super(message); }
}

export const configApi = {
  get: () => req<ConfigPayload>("/api/config"),
  async put(patch: Config, version: string): Promise<ConfigPayload> {
    try {
      return await req<ConfigPayload>("/api/config", { method: "PUT", body: JSON.stringify({ patch, version }) });
    } catch (e) {
      if (e instanceof ApiError) {
        let detail: { message?: string; errors?: string[] } = {};
        try { detail = JSON.parse(e.message); } catch { detail = { message: e.message }; }
        throw new ConfigSaveError(detail.message || e.message, detail.errors ?? [], e.status);
      }
      throw e;
    }
  },
};

/* ---------------------------------------------------------------------------------------------- paths */

export function getPath(obj: unknown, path: string[]): unknown {
  let cur: unknown = obj;
  for (const p of path) {
    if (cur == null || typeof cur !== "object") return undefined;
    cur = (cur as Record<string, unknown>)[p];
  }
  return cur;
}

/** Immutable set: a copy of `obj` with `value` at `path` (objects on the way are copied, missing ones created). */
export function setPath<T extends Config>(obj: T, path: string[], value: unknown): T {
  if (!path.length) return value as T;
  const [head, ...rest] = path;
  const cur = (obj ?? {}) as Config;
  return { ...cur, [head]: setPath((cur[head] ?? {}) as Config, rest, value) } as T;
}

const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Only the leaves that differ, as a nested patch for PUT /api/config (arrays are replaced whole). */
export function diffPatch(original: Config, draft: Config): Config {
  const out: Config = {};
  for (const key of new Set([...Object.keys(original ?? {}), ...Object.keys(draft ?? {})])) {
    const a = original?.[key], b = draft?.[key];
    if (isObj(a) && isObj(b)) {
      const sub = diffPatch(a, b);
      if (Object.keys(sub).length) out[key] = sub;
    } else if (!same(a, b)) {
      out[key] = b === undefined ? null : b;
    }
  }
  return out;
}

export function countLeaves(patch: Config): number {
  return Object.values(patch).reduce<number>((n, v) => n + (isObj(v) ? countLeaves(v) : 1), 0);
}

/* ---------------------------------------------------------------------------------------------- schema */

/** Follow `$ref` (and a single-entry allOf, which pydantic uses for described refs). */
export function resolve(root: JsonSchema, node: JsonSchema | undefined): JsonSchema {
  let n = node ?? {};
  for (let i = 0; i < 8; i++) {
    if (n.$ref) {
      const name = n.$ref.split("/").pop()!;
      const target = root.$defs?.[name] ?? {};
      const { $ref: _r, ...rest } = n; // eslint-disable-line @typescript-eslint/no-unused-vars
      n = { ...target, ...rest };
    } else if (n.allOf?.length === 1) {
      const { allOf, ...rest } = n;
      n = { ...allOf[0], ...rest };
    } else break;
  }
  return n;
}

/** The schema node at a config path (e.g. ["pipeline","steps","visual","max_keyframes"]). */
export function schemaAt(root: JsonSchema, path: string[]): JsonSchema | undefined {
  let node: JsonSchema | undefined = root;
  for (const p of path) {
    node = resolve(root, node);
    const nonNull = node.anyOf?.map((s) => resolve(root, s)).find((s) => s.type !== "null");
    if (nonNull) node = nonNull;
    node = node.properties?.[p];
    if (!node) return undefined;
  }
  return resolve(root, node);
}

export type FieldKind =
  | { kind: "switch" }
  | { kind: "select"; options: string[]; nullable: boolean }
  | { kind: "number"; integer: boolean; min?: number; max?: number; nullable: boolean }
  | { kind: "text"; nullable: boolean }
  | { kind: "list"; options?: string[] }
  | { kind: "object" };

/** Which control renders a schema node. */
export function fieldKind(root: JsonSchema, raw: JsonSchema): FieldKind {
  const node = resolve(root, raw);
  let nullable = false;
  let n = node;
  if (node.anyOf) {
    const parts = node.anyOf.map((s) => resolve(root, s));
    nullable = parts.some((s) => s.type === "null");
    n = { ...node, ...(parts.find((s) => s.type !== "null") ?? {}) };
  }
  if (n.enum) return { kind: "select", options: n.enum.map(String), nullable };
  const t = Array.isArray(n.type) ? n.type.find((x) => x !== "null") : n.type;
  if (t === "boolean") return { kind: "switch" };
  if (t === "integer" || t === "number") return { kind: "number", integer: t === "integer", min: n.minimum, max: n.maximum, nullable };
  if (t === "array") {
    const items = resolve(root, n.items);
    return { kind: "list", options: items.enum?.map(String) };
  }
  if (t === "object" || n.properties) return { kind: "object" };
  return { kind: "text", nullable };
}

/** Field label: the schema title, else the key in words ("max_keyframes" → "Max keyframes"). */
export function labelFor(key: string, node?: JsonSchema): string {
  const t = node?.title && node.title.toLowerCase().replace(/ /g, "_") !== key.toLowerCase() ? node.title : null;
  const words = (t ?? key).replace(/_/g, " ").trim();
  const sentence = words.charAt(0).toUpperCase() + words.slice(1);
  return sentence.replace(/\b(ai|ocr|api|fsrs)\b/gi, (m) => m.toUpperCase());
}

/** Parse what the user typed into a number/text/list field; `undefined` = invalid (keep the draft unchanged). */
export function parseInput(kind: FieldKind, text: string): unknown {
  const s = text.trim();
  if (kind.kind === "number") {
    if (!s) return kind.nullable ? null : undefined;
    const v = Number(s);
    if (!Number.isFinite(v) || (kind.integer && !Number.isInteger(v))) return undefined;
    return v;
  }
  if (kind.kind === "list") return s ? s.split(/[,\s]+/).map((x) => x.trim()).filter(Boolean) : [];
  if (kind.kind === "text") return s ? s : (kind.nullable ? null : "");
  return text;
}

/** Client-side bounds check (the server validates everything again). */
export function fieldError(kind: FieldKind, value: unknown): string | null {
  if (kind.kind !== "number" || value == null) return null;
  const v = value as number;
  if (kind.min !== undefined && v < kind.min) return `At least ${kind.min}`;
  if (kind.max !== undefined && v > kind.max) return `At most ${kind.max}`;
  return null;
}

/* ---------------------------------------------------------------------------------------------- origins */

/** Where a value comes from; a parent set as a whole (e.g. OCR_LANGUAGES) counts for its children. */
export function originOf(origins: Record<string, Origin>, path: string[]): Origin {
  const key = path.join(".");
  if (origins[key]) return origins[key];
  const child = Object.entries(origins).find(([k]) => k.startsWith(key + "."));
  if (child && (child[1].source === "env" || child[1].source === ".env")) return child[1];
  return child?.[1] ?? { source: "default" };
}

export const isLocked = (o: Origin) => o.source === "env" || o.source === ".env";

export function originText(o: Origin): string | null {
  if (o.source === ".env") return `Set by ${o.var} in ${envFile()}`;
  if (o.source === "env") return `Set by ${o.var} in the environment`;
  return null;
}

/* ---------------------------------------------------------------------------------------------- steps */

/** Options of a step other than `enabled`, in schema order. */
export function stepOptionKeys(root: JsonSchema, step: string): string[] {
  const node = schemaAt(root, ["pipeline", "steps", step]);
  return Object.keys(node?.properties ?? {}).filter((k) => k !== "enabled");
}

/** Steps a kind skips, as stored (pipeline.per_source.<kind>.skip). */
export function skipsFor(config: Config, kind: string): string[] {
  return (config?.pipeline?.per_source?.[kind]?.skip as string[] | undefined) ?? [];
}

/** Toggle a step in a kind's skip list; an empty list removes the kind's entry. */
export function toggleSkip(config: Config, kind: string, step: string): Config {
  const cur = skipsFor(config, kind);
  const next = cur.includes(step) ? cur.filter((s) => s !== step) : [...cur, step];
  const perSource = { ...(config.pipeline?.per_source ?? {}) };
  if (next.length) perSource[kind] = { ...(perSource[kind] ?? {}), skip: next };
  else delete perSource[kind];
  return setPath(config, ["pipeline", "per_source"], perSource);
}

/** The steps a save of this kind would go through with this (draft) config — mirrors the backend's configured_steps. */
export function plannedSteps(steps: StepInfo[], config: Config, kind: string): string[] {
  const skip = new Set(skipsFor(config, kind));
  const out: string[] = [];
  for (const s of steps) {
    const enabled = config?.pipeline?.steps?.[s.name]?.enabled !== false;
    if (!s.required && (!enabled || skip.has(s.name))) continue;
    if (s.requires.some((r) => !out.includes(r))) continue;
    out.push(s.name);
  }
  return out;
}

export const KIND_LABEL: Record<string, string> = {
  instagram: "Instagram", youtube: "YouTube", tiktok: "TikTok", x: "X", reddit: "Reddit", hn: "Hacker News",
  bluesky: "Bluesky", web: "Web pages", image: "Screenshots & images", video: "Screen recordings", note: "Saved answers",
  creator: "Following creators", document: "Documents", audio: "Audio",
};
