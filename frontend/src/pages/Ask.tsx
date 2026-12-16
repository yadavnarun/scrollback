import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronsUpDown, History, Layers, Plus, SquarePen, X } from "lucide-react";
import {
  Chip, ChipRow, CitationSheet, ErrorState, errorText, Icon, IconButton, isNotFound, NotFound, PageHeader, Sheet, SheetHeading,
  SheetOption, TopBar, toast, topicHue, useApi,
} from "../components/kit";
import { Skeleton } from "../components/ui/skeleton";
import { api, askStream, req, type ChatMessage, type Citation, type Scope } from "../lib/api";
import { track } from "../lib/track"; // self-learning signals
import { buildSuggestions } from "../lib/ask";
import { liveCitations } from "../lib/markdown";
import { kindLabel } from "../lib/share";
import { smooth } from "../lib/ux";
import { cn } from "../lib/utils";
import { Answer, Composer, HistorySheet, Question, Welcome } from "./ask/parts";
import { ScopeSheet, scopeVault, useMe, VaultDot, vaultCounts } from "../components/vaults";
import { parseScope, useScope, type ScopeId } from "../lib/scope";
import { canAdd, hasShared, scopeName, vaultName } from "../lib/vaults";

type Conv = { id: number; title: string; scope?: string | null; created_at: string };
const KINDS = ["instagram", "youtube", "tiktok", "x", "reddit", "hn", "bluesky", "web", "document", "audio", "image"];

/* Deleting a conversation is optimistic with a few seconds to undo; the DELETE goes out when the toast is gone.
 * Pending deletes live outside the component so leaving Ask doesn't cancel them, and closing the tab sends them. */
const UNDO_MS = 5000;
const pendingDeletes = new Map<number, ReturnType<typeof setTimeout>>();
const sendDelete = (id: number, keepalive = false) => req(`/api/conversations/${id}`, { method: "DELETE", keepalive });
if (typeof window !== "undefined") {
  addEventListener("pagehide", () => {
    for (const [id, t] of pendingDeletes) { clearTimeout(t); pendingDeletes.delete(id); sendDelete(id, true).catch(() => {}); }
  });
}

export default function Ask() {
  const { cid } = useParams();
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const topics = useApi(["topics"], () => api.topics());
  const stats = useApi(["stats"], () => api.stats());
  const recent = useApi(["ask", "recent-saves"], () => api.reels({ limit: 6 }).then((p) => p.items).catch(() => []));
  const convs = useApi<Conv[]>(["conversations"], () => api.conversations());
  const [convId, setConvId] = useState<number | null>(cid ? Number(cid) : null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conv, setConv] = useState<{ loading: boolean; error: unknown }>({ loading: !!cid, error: null });
  const [reload, setReload] = useState(0);
  // "Ask about this" from Search arrives as ?q=… — prefill, don't send
  const [input, setInput] = useState(() => params.get("q") ?? "");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [peek, setPeek] = useState<Citation | null>(null);
  const [sheet, setSheet] = useState<null | "history" | "scope" | "library">(null);
  const libraryScope = useScope();
  const me = useMe();
  const vaults = me.data?.vaults;
  const shared = hasShared(vaults);
  // An open conversation keeps the scope it was asked in; a new one uses the library you're looking at.
  const [convScope, setConvScope] = useState<ScopeId | null>(null);
  const [saved, setSaved] = useState<Set<number>>(new Set());
  const [gone, setGone] = useState<Set<number>>(() => new Set(pendingDeletes.keys()));
  const bottom = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  // token boundaries of the answer being streamed, so new chunks can fade in
  const [bounds, setBounds] = useState<number[]>([]);
  const streamLen = useRef(0);

  const scopeTopic = params.get("topic") ? Number(params.get("topic")) : null;
  const scopeKind = params.get("kind");
  const topicName = topics.data?.find((t) => t.id === scopeTopic)?.name;
  const scope: Scope | undefined = scopeTopic || scopeKind ? { topic_ids: scopeTopic ? [scopeTopic] : [], kinds: scopeKind ? [scopeKind] : [] } : undefined;

  useEffect(() => {
    if (!params.has("q")) return;
    const p = new URLSearchParams(params); p.delete("q");
    setParams(p, { replace: true });
    box.current?.focus();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Open a past conversation. A deleted (or mistyped) one shows "not found" instead of a silently empty Ask.
  useEffect(() => {
    if (!cid) { setConvId(null); setConvScope(null); setMessages([]); setConv({ loading: false, error: null }); return; }
    const id = Number(cid);
    if (id === convId && messages.length) return; // the one we're streaming into just got its id
    setMessages([]);
    if (!Number.isInteger(id) || id <= 0) { setConvId(null); setConv({ loading: false, error: { status: 404 } }); return; }
    setConvId(id); setConv({ loading: true, error: null });
    let live = true;
    api.conversation(id).then((c) => {
      if (!live) return;
      setConvScope(c.scope ? parseScope(c.scope) : "all");
      // past answers can cite saves deleted since: keep only citations that still lead somewhere
      setMessages(c.messages.map((m) => (m.role === "assistant" && m.citations.length ? { ...m, ...liveCitations(m.content, m.citations) } : m)));
      setConv({ loading: false, error: null });
    }).catch((e) => {
      if (!live) return;
      if (isNotFound(e)) setConvId(null); // asking from here starts a new conversation
      setConv({ loading: false, error: e });
    });
    return () => { live = false; };
  }, [cid, reload]); // eslint-disable-line react-hooks/exhaustive-deps

  // follow the answer down — instantly while it streams (smooth scrolling every token judders), and only if the
  // reader hasn't scrolled up to re-read something
  useEffect(() => {
    if (!messages.length) return;
    const nearBottom = innerHeight + scrollY > document.documentElement.scrollHeight - 260;
    if (busy && !nearBottom && streamLen.current > 0) return;
    bottom.current?.scrollIntoView({ behavior: busy && streamLen.current > 0 ? "auto" : smooth(), block: "end" });
  }, [messages, status]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = box.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 132)}px`; }
  }, [input]);

  async function send(question: string) {
    question = question.trim();
    if (!question || busy) return;
    setInput(""); setBusy(true); setStatus("Searching your library…"); setConv({ loading: false, error: null });
    track({ kind: "ask", data: { q: question, follow_up: convId != null } }); // learning signal
    streamLen.current = 0; setBounds([]);
    setMessages((m) => [...m, { role: "user", content: question, citations: [] }, { role: "assistant", content: "", citations: [] }]);
    const last = (f: (m: ChatMessage) => ChatMessage) => setMessages((ms) => [...ms.slice(0, -1), f(ms[ms.length - 1])]);
    await askStream(question, convId, {
      onStatus: (s) => setStatus(s.replace(/\byour reels\b/i, "your library")),
      onMeta: (meta) => {
        if (meta.scope) setConvScope(parseScope(meta.scope));
        const n = meta.sources.length;
        setStatus(n ? `Reading ${n} save${n > 1 ? "s" : ""}…` : null);
        last((m) => ({ ...m, citations: meta.sources }));
        if (meta.conversation_id !== convId) { setConvId(meta.conversation_id); nav(`/ask/${meta.conversation_id}?${params}`, { replace: true }); }
      },
      onToken: (t) => {
        setStatus(null);
        const at = streamLen.current;
        streamLen.current += t.length;
        setBounds((b) => [...b, at]);
        last((m) => ({ ...m, content: m.content + t }));
      },
      onDone: (messageId) => { if (messageId) last((m) => ({ ...m, id: messageId })); },
      onError: (msg) => last((m) => ({ ...m, content: (m.content ? m.content + "\n\n" : "") + `**Couldn't finish:** ${msg}` })),
    }, undefined, scope, convId == null ? libraryScope : null).catch((e) => last((m) => ({ ...m, content: `**Couldn't answer.** ${errorText(e)}` })));
    setBusy(false); setStatus(null);
    qc.invalidateQueries({ queryKey: ["conversations"] });
  }

  async function saveAnswer(id: number) {
    setSaved((s) => new Set(s).add(id)); // optimistic
    // Asked in a shared vault you can add to: the answer goes there too (else your personal vault).
    const into = askVault && askVault.kind === "shared" && canAdd(askVault) ? askVault : null;
    try {
      const r = await api.saveAnswer(id, into ? [into.id] : undefined);
      toast(r.duplicate ? "Already in your library" : into ? `Saved to ${into.name} — it'll be filed and its key points join your Recall` : "Saved — it'll be filed and its key points join Recall");
    }
    catch (e) { setSaved((s) => { const n = new Set(s); n.delete(id); return n; }); toast(`Couldn't save. ${errorText(e)}`); }
  }

  function deleteConv(id: number) {
    const wasOpen = convId === id;
    setGone((g) => new Set(g).add(id));
    if (wasOpen) { setSheet(null); nav(`/ask?${params}`); }
    const t = setTimeout(() => {
      pendingDeletes.delete(id);
      sendDelete(id).then(() => qc.invalidateQueries({ queryKey: ["conversations"] })).catch((e) => {
        setGone((g) => { const n = new Set(g); n.delete(id); return n; });
        toast(`Couldn't delete that conversation. ${errorText(e)}`);
      });
    }, UNDO_MS);
    pendingDeletes.set(id, t);
    toast("Conversation deleted", {
      duration: UNDO_MS,
      action: {
        label: "Undo",
        onClick: () => {
          if (!pendingDeletes.has(id)) return; // already gone
          clearTimeout(t); pendingDeletes.delete(id);
          setGone((g) => { const n = new Set(g); n.delete(id); return n; });
          if (wasOpen) nav(`/ask/${id}?${params}`);
        },
      },
    });
  }

  const history = useMemo(() => convs.data?.filter((c) => !gone.has(c.id)), [convs.data, gone]);
  const suggestions = useMemo(() => buildSuggestions(topics.data ?? [], recent.data ?? []), [topics.data, recent.data]);
  const setScope = (p: Record<string, string>) => { setParams(p, { replace: true }); setSheet(null); };
  const openHistory = () => { convs.refetch(); setSheet("history"); };
  const opening = !!cid && conv.loading && !messages.length;
  const chatting = messages.length > 0 || opening;
  const missing = !!cid && !!conv.error && !messages.length;
  const ready = stats.data?.ready;
  const askScope: ScopeId = chatting && convScope ? convScope : libraryScope;
  const askVault = scopeVault(askScope, vaults);
  const askLabel = askScope === "all" ? "Everything" : askVault ? vaultName(askVault) : scopeName(askScope, vaults);

  const scopeRow = (
    <ChipRow className={chatting ? "mb-1" : undefined}>
      {shared && (chatting
        ? <span className="inline-flex h-9 flex-none items-center gap-2 rounded-full px-3 text-sm font-semibold text-muted-foreground shadow-[inset_0_0_0_1px_var(--border)]">
            {askVault ? <VaultDot vault={askVault} /> : null}<span className="sr-only">Asked in </span>{askLabel}
          </span>
        : <button type="button" onClick={() => setSheet("library")} aria-label={`Answer from: ${askLabel}. Change`} aria-haspopup="dialog"
            className="relative inline-flex h-9 flex-none items-center gap-2 rounded-full bg-muted pr-2.5 pl-3 text-sm font-semibold text-foreground press after:absolute after:-inset-y-1.5 after:inset-x-0 after:content-[''] hover:bg-secondary">
            {askVault ? <VaultDot vault={askVault} /> : <Layers className="size-4 text-muted-foreground" />}{askLabel}<ChevronsUpDown className="size-3.5 text-subtle-foreground" />
          </button>)}
      <Chip pressed={!scope} onClick={() => setScope({})}>{shared ? "Any topic" : "Everything"}</Chip>
      {scopeTopic && (
        <Chip tone="topic" pressed className={`tc-${topicHue(topicName || "")}`} onClick={() => setScope({})} aria-label={`Remove limit: ${topicName || "topic"}`}>
          <i className="size-2 rounded-[2px] bg-current opacity-80" />{topicName || "Topic"}<X />
        </Chip>
      )}
      {scopeKind && <Chip pressed onClick={() => setScope({})} aria-label={`Remove limit: ${kindLabel(scopeKind)}`}><Icon name={scopeKind} />{kindLabel(scopeKind)}<X /></Chip>}
      <Chip tone="ghost" onClick={() => setSheet("scope")}><Plus />Limit to…</Chip>
    </ChipRow>
  );

  return (
    <div className="ask">
      {chatting ? (
        <TopBar title="Ask">
          <IconButton label="Past conversations" onClick={openHistory}><History /></IconButton>
          <IconButton label="New conversation" onClick={() => nav(`/ask?${params}`)}><SquarePen /></IconButton>
        </TopBar>
      ) : (
        <PageHeader title="Ask" eyebrow={ready ? `${ready} save${ready === 1 ? "" : "s"} to draw on` : " "}>
          <IconButton label="Past conversations" onClick={openHistory}><History /></IconButton>
        </PageHeader>
      )}

      {scopeRow}
      {askVault?.kind === "shared" && (
        <p className="mt-1.5 mb-1 flex items-start gap-2 text-meta text-muted-foreground">
          <VaultDot vault={askVault} className="mt-[5px] size-2" />
          <span className="min-w-0 text-pretty">
            {askVault.context
              ? <>Answers in <b className="font-semibold text-foreground">{askVault.name}</b> lean on its context: <i className="line-clamp-2 inline">“{askVault.context}”</i></>
              : <>Answers come only from <b className="font-semibold text-foreground">{askVault.name}</b> · {vaultCounts(askVault)}</>}
          </span>
        </p>
      )}

      {missing ? (
        isNotFound(conv.error) || (conv.error as { status?: number })?.status === 404
          ? <NotFound title="This conversation was deleted">Maybe on another device. Ask something new below, or pick up another one from your history.</NotFound>
          : <ErrorState error={conv.error} onRetry={() => setReload((n) => n + 1)} />
      ) : opening ? (
        <div className="pt-4" aria-busy="true" aria-label="Loading the conversation">
          <Skeleton className="h-6 w-4/5" /><Skeleton className="mt-2 h-6 w-1/2" />
          <div className="mt-5 flex gap-2"><Skeleton className="h-[60px] w-[216px] rounded-xl" /><Skeleton className="h-[60px] w-[216px] rounded-xl" /></div>
          {[92, 100, 84, 60].map((w, i) => <Skeleton key={i} className="mt-4 h-4" style={{ width: `${w}%` }} />)}
        </div>
      ) : !chatting ? (
        <Welcome topicName={topicName} suggestions={suggestions} onPick={send} disabled={busy} recent={history ?? []} />
      ) : (
        <div className="pt-4">
          {messages.map((m, i) => {
            if (m.role === "user") {
              return (
                <div key={i} className={cn(i > 0 && "mt-10 border-t border-border pt-8")}>
                  <Question text={m.content} />
                </div>
              );
            }
            const streaming = busy && i === messages.length - 1;
            return (
              <Answer key={i} m={m} question={messages[i - 1]?.role === "user" ? messages[i - 1].content : null} streaming={streaming} status={status} bounds={bounds} onCite={setPeek}
                saved={!!m.id && saved.has(m.id)} onSave={() => m.id && saveAnswer(m.id)} />
            );
          })}
        </div>
      )}
      {/* The end of the conversation: scrolling here leaves it just clear of the composer (its height is measured). */}
      <div ref={bottom} aria-hidden className="scroll-mb-[calc(var(--composer-h,112px)+var(--tabbar-h)+env(safe-area-inset-bottom)+12px)]" />
      <div aria-hidden style={{ height: "max(0px, calc(var(--composer-h, 112px) - 80px))" }} />

      <Composer ref={box} value={input} onChange={setInput} onSend={() => send(input)} busy={busy}
        placeholder={topicName ? `Ask about ${topicName}…` : chatting ? "Ask a follow-up…" : askScope !== "all" ? `Ask ${askLabel}…` : "Ask anything you've saved…"}
        onFocusChange={(f) => {
          if (f && messages.length) setTimeout(() => bottom.current?.scrollIntoView({ behavior: smooth(), block: "end" }), 250);
        }} />

      {peek && <CitationSheet c={peek} onClose={() => setPeek(null)} />}

      {sheet === "scope" && (
        <Sheet onClose={() => setSheet(null)} label="Only use…">
          <SheetHeading>Only use…</SheetHeading>
          {(topics.data ?? []).map((t) => (
            <SheetOption key={t.id} className={`tc-${topicHue(t.name)}`} onClick={() => setScope({ topic: String(t.id) })}
              icon={<span className="grid size-5 flex-none place-items-center"><i className="size-2.5 rounded-[3px] bg-(--tc)" /></span>}
              trailing={<span className="tabular text-meta font-semibold text-subtle-foreground">{t.count}</span>}>
              {t.name}
            </SheetOption>
          ))}
          <h3 className="mt-5 mb-1 font-display text-base leading-[22px] font-semibold tracking-[-0.012em]">From one place</h3>
          {KINDS.map((k) => (
            <SheetOption key={k} onClick={() => setScope({ kind: k })} icon={<Icon name={k} />}>{kindLabel(k)}</SheetOption>
          ))}
        </Sheet>
      )}

      {sheet === "library" && <ScopeSheet onClose={() => setSheet(null)} />}

      {sheet === "history" && (
        <HistorySheet items={history} loading={convs.isFetching} error={convs.error} current={convId} onClose={() => setSheet(null)} onDelete={deleteConv}
          scopeLabel={shared ? (c) => ({ label: scopeName(c.scope, vaults), vault: scopeVault(parseScope(c.scope), vaults) }) : undefined}
          onOpen={(id) => { setSheet(null); nav(`/ask/${id}`); }} />
      )}
    </div>
  );
}
