import { SSEParser } from "./util";
import { getScope, withScope, type ScopeId } from "./scope";
import { rememberDeployment, type Deployment } from "./deployment";
import type { ModelStatus } from "./models";

export type TopicRef = { id: number; name: string };
export type ReelCard = {
  id: number; kind: string; source_key: string; url: string | null; source_title: string | null; status: "queued" | "processing" | "ready" | "failed";
  error: string | null; error_code: string | null; current_step: string | null; title: string | null; summary: string | null;
  thumb_aspect: "portrait" | "landscape"; partial?: boolean; link_reason?: string | null;
  /** Connected list only: how it connects (same_idea, builds_on, …) and the researched things both mention */
  link_kind?: string | null; shared_nodes?: string[];
  thumb_url: string | null; creator_handle: string | null; topics: TopicRef[]; note: string | null;
  created_at: string | null; snippet?: string; match?: string;
  /** "PDF", "DOCX", "MP3"… for documents and audio (null otherwise; absent on older servers) */
  file_type?: string | null;
  /** From the sample library (Settings removes it) */
  sample?: boolean;
};
/** The knowledge graph (GET /api/graph): saves (r<id>), Deeper research (n<id>) and names shared by saves (e:<name>). */
export type GraphNode = {
  id: string; type: "save" | "node" | "name"; ref?: number; label: string; kind?: string;
  theme?: number | null; subtheme?: number | null; topic?: string | null; thumb?: string | null;
};
export type GraphEdge = { source: string; target: string; type: "link" | "mention" | "via" | "name" | "similar"; kind?: string; score?: number; label?: string; verdict?: string | null };
export type ThemeRef = { id: number; name: string; description: string | null; level: number; parent_id: number | null; size: number };
export type GraphData = { nodes: GraphNode[]; edges: GraphEdge[]; themes: ThemeRef[] };
export type ThemeT = {
  id: number; name: string; description: string | null; terms: string[]; count: number; level: number; items: ReelCard[];
  subthemes?: ThemeT[];
};
export type ThemeDetail = {
  id: number; name: string; description: string | null; terms: string[]; level: number; parent: { id: number; name: string } | null;
  subthemes: { id: number; name: string; count: number }[]; items: ReelCard[];
};
/** The original file behind a `document` save (detail only). `url` opens/downloads it; null when it wasn't kept. */
export type DocumentInfo = {
  format: string; label: string; mime: string; pages: number | null; words: number | null; author: string | null;
  doc_title: string | null; published: string | null; size_bytes: number | null; filename: string | null; url: string | null;
  origin: "upload" | "link";
};
/** One part of a long document's summary ("pp. 1–12", "Section 3"). */
export type OutlinePart = { where: string; summary: string };
export type InsightT = { id: number; text: string; importance: "core" | "supporting" | "trivia"; in_recall: boolean;
  kind: "fact" | "principle" | "tactic"; try_it: string | null; practicing: boolean; at_s: number | null;
  feedback?: "not_useful" | null };
export type PracticeT = { id: number; insight_id: number; text: string; try_it: string | null; status: "planned" | "done" | "dropped";
  week_start: string; reel_id: number; reel_title: string | null; kind: string; thumb_url: string | null };
export type ReelDetail = ReelCard & {
  insights: InsightT[]; tags: string[]; collections?: { id: number; name: string; source: "user" | "ai" | "auto" }[]; caption: string | null; transcript_original: string | null;
  transcript_lang: string | null; transcript_en: string | null; screen_text: string | null;
  body_text: string | null; image_urls: string[]; transcript_segments: { start: number; end: number; text: string }[];
  video_url: string | null; features: Record<string, unknown>; duration_s: number | null; posted_at: string | null;
  metrics: { views: number | null; likes: number | null; comments: number | null } | null;
  error_detail?: string | null;
  /** the vaults holding it that the reader is in (with the vault-wide note) */
  vaults?: { id: number; name: string; kind: "personal" | "shared"; role: "owner" | "editor" | "viewer" | null; note: string | null; added_at: string | null }[];
  /** false: the reader only views every vault holding it (read-only UI) */
  can_edit?: boolean;
  /** documents: the original file's facts (absent on older servers) */
  document?: DocumentInfo | null;
  /** audio saves: the playable file (video_url stays null) */
  audio_url?: string | null;
  /** long documents summarised in parts */
  outline?: OutlinePart[] | null;
  /** Deeper: what the save mentions, researched on the web (absent on older servers) */
  deeper?: Deeper;
};
export type NodeKind = "paper" | "book" | "person" | "organization" | "tool" | "concept" | "claim" | "event" | "place" | "media";
export type Verdict = "supports" | "nuances" | "contradicts" | "unclear";
export type NodeCard = { id: number; name: string; kind: NodeKind; summary: string | null; status: string; year: number | null; sources: number };
export type DeeperNode = NodeCard & { mention: string | null; check: { verdict: Verdict; note: string } | null; via_node_id: number | null };
export type Deeper = { status: "queued" | "running" | "done" | "failed" | null; error?: string | null; mode: "auto" | "manual" | "off"; nodes: DeeperNode[] };
export type NodeSource = { n: number; title: string; url: string | null; site: string };
export type NodeDetail = NodeCard & {
  body: string | null; facts: { text: string; source: number | null }[]; source_list: NodeSource[];
  leads: { name: string; kind: NodeKind; why: string }[];
  paper: { title: string; doi: string | null; year: number | null; authors: string[]; venue: string | null; cited_by: number | null; url: string | null } | null;
  researched_at: string | null; expanding: boolean; expanded_at: string | null; can_edit: boolean;
  saves: (ReelCard & { mention: string | null; check: { verdict: Verdict; note: string } | null })[];
  children: NodeCard[]; parents: NodeCard[];
};
export type Topic = { id: number; name: string; description: string | null; count: number };
/** `models`: the worker's first-run model download (lib/models.ts); null before a worker has reported, absent on older servers. */
export type Stats = { total: number; ready: number; processing: number; failed: number; worker_alive: boolean; models?: ModelStatus | null };
export type RecallCard = { id: number; question: string; answer: string; insight: string; reel_id: number; reel_title: string | null;
  kind: string; thumb_url: string | null; reps: number };
export type Creator = { id: number; handle: string; name: string | null; platform: string; url: string | null; followed: boolean; count: number };
export type CreatorItem = { id: number; title: string | null; hook: string | null; format: string | null; duration_s: number | null;
  views: number | null; likes: number | null; comments: number | null; thumb_url: string | null; kind: string };
export type CreatorDetail = { id: number; handle: string; name: string | null; platform: string; url: string | null; followed: boolean;
  last_polled_at: string | null; poll_error: string | null; count: number; avg_views: number | null; top: CreatorItem[];
  analysis: string | null; analysis_citations: Citation[]; analysis_at: string | null };
export type ListQuery = { topic_id?: number; status?: string; kind?: string; creator_id?: number; tag?: string; technique?: string; collection_id?: number; from?: string; to?: string; cursor?: string | null; limit?: number };
export type Page = { items: ReelCard[]; total: number; next_cursor: string | null };
export type Scope = { topic_ids?: number[]; kinds?: string[] };
export type Citation = { n: number; reel_id: number; title: string; creator_handle: string | null; thumb_url: string | null; kind?: string; node_id?: number };
export type ChatMessage = { id?: number; role: "user" | "assistant"; content: string; citations: Citation[] };
/** The active AI provider as `/api/settings` describes it (provider-neutral; see backend/app/ai). */
export type AiStatus = {
  provider: string; label: string | null; ok: boolean; detail: string;
  health: { ok: boolean; detail: string; binary: string | null; missing_keys: string[] } | null;
  capabilities: { schema: "native" | "prompt"; images: "native" | "path" | "none"; streaming: "tokens" | "once" } | null;
  /** model per task: pipeline (understanding), ask (answers), fast (query planning) */
  models: Partial<Record<"pipeline" | "ask" | "fast", string | null>>;
  available?: string[];
};
export type AppSettings = {
  cookies_uploaded: boolean; cookies_updated_at: string | null; claude_cli_available: boolean;
  models: Record<string, string>; reddit_configured?: boolean; last_backup?: string | null;
  /** absent on older backends — fall back to `claude_cli_available` */
  ai?: AiStatus;
  /** how the server runs: Docker (.env + docker compose) or natively on a Mac (backend/.env); absent on older backends */
  deployment?: Deployment;
};
/** POST /api/settings/ai/test: one small call to the active AI provider. */
export type AiTest = { ok: boolean; message: string; detail?: string | null; kind?: string | null };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** What a save / upload answers (docs/design/vaults.md › Sharing flow). `duplicate` is true only when the sharer
 *  could already see it; `added_to` are the vaults it was newly added to. */
export type ShareReply = { id: number; status: string; duplicate: boolean; retried?: boolean; previous_status?: string | null;
  vault_ids?: number[]; added_to?: number[]; followed_creator?: { id: number; handle: string; platform: string } };

/**
 * fetch() for the API. Scoped GETs get `?scope=` (the scope of the query being fetched; see lib/scope.ts).
 * A 401 sends the page to /login unless `authRedirect: false` (public pages: invite links).
 */
export async function req<T>(path: string, init: RequestInit = {}, opts: { authRedirect?: boolean } = {}): Promise<T> {
  path = withScope(path, getScope(), init.method ?? "GET");
  const headers = init.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : undefined;
  const r = await fetch(path, { credentials: "include", headers, ...init });
  if (r.status === 401 && !path.endsWith("/login") && opts.authRedirect !== false) {
    const next = encodeURIComponent(location.pathname + location.search);
    if (!location.pathname.startsWith("/login")) location.assign(`/login?next=${next}`);
    throw new ApiError(401, "Not signed in");
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { const b = await r.json(); msg = typeof b.detail === "string" ? b.detail : JSON.stringify(b.detail); }
    catch { if (r.status === 413) msg = "That file is too big to save."; } // a proxy's HTML page, not the server's words
    throw new ApiError(r.status, msg);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  login: (token: string) => req("/api/login", { method: "POST", body: json({ token }) }),
  logout: () => req("/api/logout", { method: "POST" }),
  me: () => req("/api/me"),
  /** `vaults`: ids to save into (default: the personal vault). */
  share: (text: string, note?: string, vaults?: number[]) =>
    req<ShareReply>("/api/reels", { method: "POST", body: json({ text, note, ...(vaults?.length ? { vaults } : {}) }) }),
  creator: (id: number) => req<CreatorDetail>(`/api/creators/${id}`),
  followCreator: (id: number, on: boolean) => req<{ followed: boolean }>(`/api/creators/${id}/follow`, { method: "POST", body: json({ on }) }),
  analyseCreator: (id: number) => req(`/api/creators/${id}/analyse`, { method: "POST" }),
  upload: (file: File, note?: string, vaults?: number[]) => {
    const fd = new FormData(); fd.append("file", file); if (note) fd.append("note", note);
    vaults?.forEach((v) => fd.append("vaults", String(v)));
    return req<ShareReply>("/api/reels/upload", { method: "POST", body: fd });
  },
  reels: (q: ListQuery = {}) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && p.set(k, String(v)));
    return req<Page>(`/api/reels?${p}`);
  },
  related: (id: number) => req<{ items: ReelCard[] }>(`/api/reels/${id}/related`),
  recallToday: (limit = 5) => req<{ cards: RecallCard[] }>(`/api/review/today?limit=${limit}`),
  grade: (cardId: number, grade: "forgot" | "fuzzy" | "good") => req(`/api/review/${cardId}`, { method: "POST", body: json({ grade }) }),
  setRecall: (insightId: number, on: boolean) => req<{ in_recall: boolean }>(`/api/insights/${insightId}/recall`, { method: "POST", body: json({ on }) }),
  creators: () => req<Creator[]>("/api/creators"),
  sources: () => req<{ kind: string; count: number }[]>("/api/sources"),
  timeline: () => req<{ month: string; count: number }[]>("/api/timeline"),
  resurface: () => req<{ item: ReelCard | null }>("/api/resurface"),
  reel: (id: number) => req<ReelDetail>(`/api/reels/${id}`),
  deeper: (id: number) => req<Deeper>(`/api/reels/${id}/deeper`),
  researchReel: (id: number) => req<Deeper>(`/api/reels/${id}/research`, { method: "POST" }),
  node: (id: number) => req<NodeDetail>(`/api/nodes/${id}`),
  expandNode: (id: number) => req<{ expanding: boolean }>(`/api/nodes/${id}/research`, { method: "POST" }),
  graph: (focus?: string, depth = 1) => req<GraphData>(`/api/graph${focus ? `?focus=${encodeURIComponent(focus)}&depth=${depth}` : ""}`),
  themes: () => req<{ themes: ThemeT[]; updated_at: string | null; building: boolean }>("/api/themes"),
  theme: (id: number) => req<ThemeDetail>(`/api/themes/${id}`),
  rebuildThemes: () => req<{ queued: boolean }>("/api/themes/rebuild", { method: "POST" }),
  obsidianSync: () => req<{ written: number; kept_yours: number; removed: number; total: number }>("/api/export/obsidian-sync", { method: "POST" }),
  researchBackfill: (limit: number) => req<{ queued: number; more: boolean }>("/api/research/backfill", { method: "POST", body: json({ limit }) }),
  patchReel: (id: number, body: { note?: string; tags?: string[]; topic_ids?: number[] }) =>
    req<ReelDetail>(`/api/reels/${id}`, { method: "PATCH", body: json(body) }),
  retry: (id: number) => req<ReelCard>(`/api/reels/${id}/retry`, { method: "POST" }),
  retryFailed: () => req<{ queued: number; skipped: number }>("/api/reels/retry-failed", { method: "POST" }),
  deleteReel: (id: number) => req(`/api/reels/${id}`, { method: "DELETE" }),
  reprocessAll: (fromStep: "understand" | "media" = "understand") => req<{ queued: number }>(`/api/reels/reprocess-all?from_step=${fromStep}`, { method: "POST" }),
  topics: () => req<Topic[]>("/api/topics"),
  topic: (id: number) => req<Topic & { synthesis: string | null; synthesis_citations: Citation[]; synthesis_at: string | null; new_since_synthesis: number; synthesis_vault_id?: number }>(`/api/topics/${id}`),
  /** (Re)write "What you know" for the topic in a vault (default: the personal vault). */
  synthesize: (id: number, vaultId?: number | null) => req(`/api/topics/${id}/synthesize${vaultId ? `?vault_id=${vaultId}` : ""}`, { method: "POST" }),
  topicSuggestions: () => req<{ id: number; from_id: number; from_name: string; into_id: number; into_name: string; reason: string | null }[]>("/api/topic-suggestions"),
  actOnSuggestion: (id: number, action: "accept" | "dismiss") => req(`/api/topic-suggestions/${id}`, { method: "POST", body: json({ action }) }),
  runTidy: () => req("/api/topic-suggestions/run", { method: "POST" }),
  digests: () => req<{ id: number; vault_id?: number; week_start: string; markdown: string; citations: Citation[]; item_count: number; created_at: string }[]>("/api/digests"),
  /** Write this week's digest for a vault scope ("personal" or "vault:<id>"; "all" means personal). */
  runDigest: (scope: ScopeId = "personal") => req(`/api/digests/run${scope === "all" ? "" : `?scope=${scope}`}`, { method: "POST" }),
  practiceWeek: () => req<PracticeT[]>("/api/practice/week"),
  planPractice: (insightId: number) => req<PracticeT>("/api/practice", { method: "POST", body: json({ insight_id: insightId }) }),
  updatePractice: (id: number, status: "done" | "dropped" | "later") => req<PracticeT>(`/api/practice/${id}`, { method: "POST", body: json({ status }) }),
  renameTopic: (id: number, name: string) => req<Topic>(`/api/topics/${id}`, { method: "PATCH", body: json({ name }) }),
  mergeTopic: (id: number, into_id: number) => req<Topic>(`/api/topics/${id}/merge`, { method: "POST", body: json({ into_id }) }),
  stats: () => req<Stats>("/api/stats"),
  /** The sample library in your own library: how many items, add it, remove it (backend/app/sample.py). */
  sampleStatus: () => req<{ count: number }>("/api/sample"),
  addSample: () => req<{ count: number; indexing: boolean }>("/api/sample", { method: "POST" }),
  removeSample: () => req<{ removed: number }>("/api/sample", { method: "DELETE" }),
  /** `quick`: only the saves containing the words, in milliseconds; the full search adds matches by meaning. */
  search: (q: string, f: { kinds?: string[]; topicIds?: number[]; quick?: boolean } = {}) => {
    const p = new URLSearchParams({ q });
    if (f.quick) p.set("quick", "true");
    f.kinds?.forEach((k) => p.append("kind", k));
    f.topicIds?.forEach((t) => p.append("topic_id", String(t)));
    return req<{ items: ReelCard[]; interpreted_as?: string | null }>(`/api/search?${p}`);
  },
  settings: () => req<AppSettings>("/api/settings").then((s) => { rememberDeployment(s.deployment); return s; }),
  testAi: () => req<AiTest>("/api/settings/ai/test", { method: "POST" }),
  uploadCookies: (file: File) => {
    const fd = new FormData(); fd.append("file", file);
    return req("/api/settings/cookies", { method: "PUT", body: fd });
  },
  conversations: () => req<{ id: number; title: string; scope?: string | null; created_at: string }[]>("/api/conversations"),
  conversation: (id: number) => req<{ id: number; title: string; scope?: string | null; messages: ChatMessage[] }>(`/api/conversations/${id}`),
  deleteConversation: (id: number) => req(`/api/conversations/${id}`, { method: "DELETE" }),
  saveAnswer: (messageId: number, vaults?: number[]) => req<{ id: number; duplicate: boolean }>(`/api/messages/${messageId}/save`,
    { method: "POST", ...(vaults?.length ? { body: json({ vaults }) } : {}) }),
};

export type AskHandlers = {
  onStatus?: (msg: string) => void;
  onMeta: (m: { conversation_id: number; sources: Citation[]; scope?: string | null }) => void;
  onToken: (t: string) => void;
  onDone: (messageId?: number) => void;
  onError: (msg: string) => void;
};

/** `vaultScope`: the library scope to answer from (omit to keep a conversation's own scope). */
export async function askStream(question: string, conversationId: number | null, h: AskHandlers, signal?: AbortSignal, scope?: Scope, vaultScope?: ScopeId | null) {
  const r = await fetch(vaultScope ? `/api/ask?scope=${vaultScope}` : "/api/ask", {
    method: "POST", credentials: "include", signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, conversation_id: conversationId, scope: scope ?? null }),
  });
  if (!r.ok || !r.body) {
    h.onError(r.status === 401 ? "Not signed in" : `Request failed (${r.status})`);
    return;
  }
  let finished = false;
  const parser = new SSEParser((event, data: any) => {
    if (event === "status") h.onStatus?.(data.message);
    else if (event === "meta") h.onMeta(data);
    else if (event === "token") h.onToken(String(data));
    else if (event === "done") { finished = true; h.onDone(data?.message_id); }
    else if (event === "error") { finished = true; h.onError(data.message); }
  });
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    parser.push(dec.decode(value, { stream: true }));
  }
  if (!finished) h.onError("The connection dropped before the answer finished.");
}
