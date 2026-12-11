import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import stream, structured
from app.models import Conversation, Message, Reel
from app.pipeline.index import Embedder
from app.profile import owner_context
from app.search import Filters, hybrid_search

log = logging.getLogger("reel.ask")

EMPTY_ANSWER = "I couldn't find anything about that in your library."
MAX_SOURCES = 8
MAX_DEEPER = 4      # Deeper notes added around the best matches
MAX_CONNECTED = 2   # explained connections of the best matches added when not found directly
EXPAND_FROM = 4     # how many of the best matches the graph is walked from
MAX_CHARS_PER_SOURCE = 2500
HISTORY_MESSAGES = 6


@dataclass
class Source:
    n: int
    reel_id: int
    title: str
    creator_handle: str | None
    text: str
    thumb_url: str | None = None
    kind: str = "web"
    node_id: int | None = None  # a Deeper note (web research about something the save `reel_id` mentions)
    role: str = "save"          # save | connected | deeper


class QueryPlanner(Protocol):
    def plan(self, question: str, history: list[dict]) -> list[str]: ...


class Answerer(Protocol):
    def stream_answer(self, question: str, history: list[dict], sources: list[Source]) -> Iterator[str]: ...
    # Optional: `uses_owner = True` -> also gets owner=<profile text>; `uses_vault = True` -> vault={name, context}.


@dataclass
class AskDeps:
    embedder: Embedder
    planner: QueryPlanner
    answerer: Answerer
    reranker: object | None = None


def _history_text(history: list[dict]) -> str:
    return "\n".join(f"{m['role']}: {m['content'][:1500]}" for m in history)


class LLMPlanner:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["queries"],
              "properties": {"queries": {"type": "array", "items": {"type": "string"}}}}

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "fast" task

    def plan(self, question, history):
        from app.prompts import render

        try:
            prompt = render("ask_plan", question=question, history=history, conversation=_history_text(history))
            data = structured(prompt, self.SCHEMA, task="fast", model=self.model, system=render("ask_plan_system"),
                              timeout=90)
            return [q for q in data.get("queries", []) if q.strip()][:3]
        except Exception:  # noqa: BLE001 — planning is an optimisation; fall back to the raw question
            return []


class LLMAnswerer:
    uses_owner = True  # self-learning: ask_events passes background on who is asking (app.profile.owner_context)
    uses_vault = True  # asked in a shared vault with a context: it goes into the system prompt

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "ask" task

    def stream_answer(self, question, history, sources, owner: str | None = None, vault: dict | None = None):
        from app.prompts import render

        prompt = render("ask_answer", question=question, sources=sources, history=history or [],
                        conversation=_history_text(history or []), owner=owner)
        system = render("ask_answer_system", vault_name=(vault or {}).get("name"),
                        vault_context=(vault or {}).get("context"))
        yield from stream(prompt, task="ask", model=self.model, system=system)


def _source_text(reel: Reel, matched: list[str], user_id: int | None = None,
                 vault_notes: list[str] | None = None) -> str:
    parts = [f"Title: {reel.title or ''}", f"Summary: {reel.summary or ''}"]
    if reel.insights:
        parts.append("Insights:\n" + "\n".join(f"- {i.text}" for i in reel.insights))
    if note := reel.note_of(user_id):
        parts.append(f"Owner's note: {note}")
    for vn in vault_notes or []:
        parts.append(f"Vault note: {vn}")
    extra = [m for m in matched if m not in "\n".join(parts)]
    if extra:
        parts.append("Relevant excerpts:\n" + "\n".join(f"... {m} ..." for m in extra))
    return "\n".join(parts)[:MAX_CHARS_PER_SOURCE]


def gather_sources(session: Session, embedder: Embedder, queries: list[str],
                   filters: Filters | None = None, reranker=None, expand: bool = True) -> list[Source]:
    """Retrieve sources for the queries. With a scoped `filters` (Filters.for_scope) only items the asker can see in
    that scope are used, with the asker's own note and the vault-wide notes of their vaults."""
    merged: dict[int, tuple[float, list[str]]] = {}
    for q in queries:
        for h in hybrid_search(session, embedder, q, limit=10, filters=filters, reranker=reranker):
            score, chunks = merged.get(h.reel_id, (0.0, []))
            merged[h.reel_id] = (max(score, h.score), chunks + [c for c in h.chunks if c not in chunks])
    top = sorted(merged.items(), key=lambda kv: -kv[1][0])[:MAX_SOURCES]
    reels = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_([rid for rid, _ in top])))}
    user_id = filters.user_id if filters else None
    note_vaults = set((filters.member_vault_ids or filters.vault_ids or []) if filters else [])
    sources = []
    for rid, (_, chunks) in top:
        r = reels.get(rid)
        if r is None:
            continue
        vnotes = [vi.note for vi in r.vault_items if vi.note and vi.vault_id in note_vaults]
        sources.append(Source(n=len(sources) + 1, reel_id=r.id, title=r.title or "Untitled reel",
                              creator_handle=r.creator.handle if r.creator else None,
                              text=_source_text(r, chunks, user_id, vnotes),
                              thumb_url=f"/media/{r.id}/thumb" if r.thumb_path else None, kind=r.kind))
    if sources and expand:
        try:
            sources += graph_sources(session, embedder, queries[0], sources, filters)
        except Exception:  # noqa: BLE001 — the graph adds depth; the answer works without it
            log.exception("graph expansion failed")
    return sources


def graph_sources(session: Session, embedder: Embedder, question: str, found: list[Source],
                  filters: Filters | None) -> list[Source]:
    """Walk the knowledge graph from the best matches: their explained connections the search didn't surface, and
    the Deeper notes (web research) about what they mention that bear on the question."""
    import numpy as np

    from app.connect import link_kind
    from app.models import Node, ReelLink, ReelNode, VaultItem

    seeds = [s.reel_id for s in found[:EXPAND_FROM]]
    have = {s.reel_id for s in found}
    vault_ids = list(filters.vault_ids or []) if filters and filters.vault_ids is not None else None
    out: list[Source] = []
    n = len(found)

    def visible_ids(ids):
        if vault_ids is None:
            return set(ids)
        return set(session.scalars(select(VaultItem.reel_id).where(VaultItem.reel_id.in_(ids), VaultItem.vault_id.in_(vault_ids or [-1]))))

    links = session.scalars(select(ReelLink).where(ReelLink.reel_id.in_(seeds) | ReelLink.other_id.in_(seeds))
                            .order_by(ReelLink.score.desc().nulls_last())).all()
    cand = []
    for l in links:
        other, via = (l.other_id, l.reel_id) if l.reel_id in seeds else (l.reel_id, l.other_id)
        if other not in have and other not in [c[0] for c in cand]:
            cand.append((other, via, l))
    ok = visible_ids([c[0] for c in cand])
    titles = {s.reel_id: s.title for s in found}
    for other, via, l in [c for c in cand if c[0] in ok][:MAX_CONNECTED]:
        r = session.get(Reel, other)
        if r is None or r.status != "ready":
            continue
        n += 1
        text = f"Connected to “{titles.get(via, '')}” ({link_kind(l).replace('_', ' ')}: {l.reason})\n" + _source_text(r, [], filters.user_id if filters else None)
        out.append(Source(n=n, reel_id=r.id, title=r.title or "Untitled", creator_handle=r.creator.handle if r.creator else None,
                          text=text[:MAX_CHARS_PER_SOURCE], thumb_url=f"/media/{r.id}/thumb" if r.thumb_path else None,
                          kind=r.kind, role="connected"))
        have.add(r.id)

    mentions = session.execute(select(ReelNode, Node).join(Node, Node.id == ReelNode.node_id)
                               .where(ReelNode.reel_id.in_(seeds), Node.status == "ready")).all()
    seen_nodes: dict[int, tuple] = {}
    for rn, node in mentions:
        seen_nodes.setdefault(node.id, (rn, node))
    if not seen_nodes:
        return out
    items = list(seen_nodes.values())
    qv = np.array(embedder.embed([question], kind="query")[0])
    nv = np.array(embedder.embed([f"{node.name}. {node.summary or ''}" for _, node in items], kind="passage"))
    sims = nv @ qv / (np.linalg.norm(nv, axis=1) * np.linalg.norm(qv) + 1e-9)
    order = np.argsort(-sims)
    best = float(sims[order[0]])
    for i in order[:MAX_DEEPER]:
        if sims[i] < best - 0.08:  # only notes about as relevant as the best one
            break
        rn, node = items[i]
        n += 1
        body = re.sub(r"\s*\[\d+\]", "", node.body or "")
        facts = "\n".join(f"- {f['text']}" for f in node.facts or [])
        srcs = "; ".join(x["title"] for x in (node.sources or [])[:4])
        check = f"\nHow it compares with the save: {rn.check['verdict']} — {rn.check.get('note', '')}" if rn.check else ""
        text = (f"Web research on “{node.name}” ({node.kind}), mentioned in the save “{titles.get(rn.reel_id, '')}”.\n"
                f"{node.summary or ''}\n{body}\nFacts:\n{facts}{check}\nFrom: {srcs}")
        out.append(Source(n=n, reel_id=rn.reel_id, title=node.name, creator_handle=None, text=text[:MAX_CHARS_PER_SOURCE],
                          kind="deeper", node_id=node.id, role="deeper"))
    return out


def ask_events(session: Session, deps: AskDeps, conversation_id: int | None, question: str,
               scope: dict | None = None, user_id: int | None = None,
               vault_scope: str | None = None) -> Iterator[tuple[str, dict | str]]:
    """Answer from the asker's library. `vault_scope` (all | personal | vault:<id>; default the conversation's, else
    all) limits retrieval; asking in one shared vault adds its context to the system prompt. `user_id` None = the
    instance owner."""
    from app.vaults import instance_owner_id, resolve_scope, vault_context

    question = question.strip()
    user_id = user_id if user_id is not None else instance_owner_id(session)
    convo = session.get(Conversation, conversation_id) if conversation_id else None
    if convo is not None and convo.user_id != user_id:
        convo = None  # someone else's conversation: start a new one (never read or append to it)
    if convo is None:
        convo = Conversation(title=question[:80], user_id=user_id, scope=vault_scope or "all")
        session.add(convo)
        session.flush()
    elif vault_scope:
        convo.scope = vault_scope
    vscope = resolve_scope(session, user_id, convo.scope)
    history = [{"role": m.role, "content": m.content} for m in convo.messages][-HISTORY_MESSAGES:]
    session.add(Message(conversation_id=convo.id, role="user", content=question))
    session.commit()

    yield "status", {"message": "Searching your library…"}
    queries = [question] + [q for q in deps.planner.plan(question, history) if q.lower() != question.lower()]
    scope = scope or {}
    filters = Filters.for_scope(vscope, kinds=scope.get("kinds") or None, topic_ids=scope.get("topic_ids") or None)
    sources = gather_sources(session, deps.embedder, queries, filters, deps.reranker)
    citations = [{"n": s.n, "reel_id": s.reel_id, "title": s.title, "creator_handle": s.creator_handle,
                  "thumb_url": s.thumb_url, "kind": s.kind, **({"node_id": s.node_id} if s.node_id else {})}
                 for s in sources]
    yield "meta", {"conversation_id": convo.id, "sources": citations, "scope": vscope.name}

    answer = ""
    try:
        if not sources:
            answer = EMPTY_ANSWER
            yield "token", answer
        else:
            extra = {"owner": owner_context(session, user_id)} if getattr(deps.answerer, "uses_owner", False) else {}
            if getattr(deps.answerer, "uses_vault", False) and (vc := vault_context(session, vscope)):
                extra["vault"] = vc
            for piece in deps.answerer.stream_answer(question, history, sources, **extra):
                answer += piece
                yield "token", piece
    except Exception as e:  # noqa: BLE001 — surfaced to the user; partial answer kept
        log.exception("ask failed")
        session.add(Message(conversation_id=convo.id, role="assistant",
                            content=(answer + "\n\n[Answer interrupted]").strip(),
                            citations=cited_only(citations, answer)))
        session.commit()
        yield "error", {"message": friendly_ask_error(e)}
        return
    kept = cited_only(citations, answer)
    msg = Message(conversation_id=convo.id, role="assistant", content=answer, citations=kept)
    session.add(msg)
    session.commit()
    # `cited`: the source numbers the answer actually cites. `meta.sources` (sent before the answer, so citations
    # can render while it streams) is everything retrieved; show only the cited ones once the answer is done.
    yield "done", {"message_id": msg.id, "cited": [c["n"] for c in kept]}


def cited_numbers(answer: str) -> set[int]:
    return {int(n) for group in re.findall(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]", answer or "")
            for n in re.split(r"\s*[,;]\s*", group)}


def cited_only(citations: list[dict], answer: str) -> list[dict]:
    """The citations the answer refers to with [n] (none if it cites nothing, e.g. "your saves don't cover it")."""
    used = cited_numbers(answer)
    return [c for c in citations if c["n"] in used]


def friendly_ask_error(e: Exception) -> str:
    from app.ai.base import ProviderError, plain_message

    if isinstance(e, ProviderError):
        return plain_message(e, "finish the answer")
    return "Couldn't finish the answer. Try asking again."
