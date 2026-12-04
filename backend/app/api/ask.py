import json
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ask import AskDeps, LLMAnswerer, LLMPlanner, ask_events
from app.auth import current_user, require_auth
from app.citations import live_citations
from app.db import get_session, get_session_factory
from app.deps import get_embedder, get_reranker
from app.models import Conversation, User
from app.vaults import resolve_scope, resolve_vault_refs

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@lru_cache
def get_ask_deps() -> AskDeps:
    return AskDeps(embedder=get_embedder(), planner=LLMPlanner(), answerer=LLMAnswerer(),
                   reranker=get_reranker())


class Scope(BaseModel):
    topic_ids: list[int] = []
    kinds: list[str] = []
    vault: str | None = None  # all | personal | vault:<id> (same as the ?scope= query parameter)


class AskIn(BaseModel):
    question: str
    conversation_id: int | None = None
    scope: Scope | None = None


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask")
def ask(body: AskIn, scope: str | None = None, user: User = Depends(current_user),
        session: Session = Depends(get_session), factory=Depends(get_session_factory)):
    """Server-sent events (status, meta, token…, done | error). Retrieval covers what the asker can see in
    `scope` (query parameter or body.scope.vault: all | personal | vault:<id>; default: the conversation's scope,
    else all). In a shared vault with a context, the context steers the answer."""
    if not body.question.strip():
        raise HTTPException(status_code=422, detail="Ask a question")
    vault_scope = scope or (body.scope.vault if body.scope else None)
    if vault_scope:
        vault_scope = resolve_scope(session, user, vault_scope).name  # 404/422 before streaming starts
    if body.conversation_id is not None:
        convo = session.get(Conversation, body.conversation_id)
        if convo is None or convo.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
    deps = get_ask_deps()
    user_id = user.id

    def gen():
        with factory() as session:
            try:
                filters = body.scope.model_dump(exclude={"vault"}) if body.scope else None
                for event, data in ask_events(session, deps, body.conversation_id, body.question, filters,
                                              user_id=user_id, vault_scope=vault_scope):
                    yield _sse(event, data)
            except Exception as e:  # noqa: BLE001
                import logging

                from app.ask import friendly_ask_error

                logging.getLogger("reel.ask").exception("ask failed")
                yield _sse("error", {"message": friendly_ask_error(e)})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class SaveIn(BaseModel):
    vaults: list[int | str] | None = None  # default: the personal vault


@router.post("/messages/{message_id}/save", status_code=201)
def save_answer(message_id: int, response: Response, body: SaveIn | None = None, user: User = Depends(current_user),
                session: Session = Depends(get_session)):
    """Keep an Ask answer as a library item: filed, searchable, and its key points join Recall."""
    from app import jobs
    from app.models import Message, Reel
    from app.vaults import add_to_vaults

    msg = session.get(Message, message_id)
    if msg is None or msg.conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Message not found")
    vault_ids = resolve_vault_refs(session, user.id, body.vaults if body else None)
    if msg.role != "assistant" or not msg.content.strip():
        raise HTTPException(status_code=422, detail="Only answers can be saved")
    key = f"note:msg:{msg.id}"
    if existing := session.scalar(select(Reel).where(Reel.source_key == key)):
        add_to_vaults(session, existing, vault_ids, user.id)
        session.commit()
        response.status_code = 200
        return {"id": existing.id, "status": existing.status, "duplicate": True}
    question = session.scalar(select(Message.content).where(Message.conversation_id == msg.conversation_id,
                                                            Message.role == "user", Message.id < msg.id)
                              .order_by(Message.id.desc()).limit(1)) or "Saved answer"
    cites = msg.citations or []
    sources = "\n".join(f"[{c['n']}] {c.get('title', '')}" for c in cites)
    body = msg.content + (f"\n\nSources:\n{sources}" if sources else "")
    reel = Reel(kind="note", source_key=key, url=None, source_title=question[:300], body_text=body,
                raw_meta={"citations": cites, "conversation_id": msg.conversation_id}, status="queued",
                current_step="fetch")
    session.add(reel)
    add_to_vaults(session, reel, vault_ids, user.id)
    jobs.enqueue(session, reel.id)
    session.commit()
    return {"id": reel.id, "status": reel.status, "duplicate": False}


@router.get("/conversations")
def conversations(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """The user's own conversations (Ask history is private)."""
    rows = session.scalars(select(Conversation).where(Conversation.user_id == user.id)
                           .order_by(Conversation.created_at.desc(), Conversation.id.desc()).limit(100))
    return [{"id": c.id, "title": c.title, "scope": c.scope, "created_at": c.created_at.isoformat()} for c in rows]


def _get(session, cid, user: User) -> Conversation:
    c = session.get(Conversation, cid)
    if c is None or c.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return c


@router.get("/conversations/{cid}")
def conversation(cid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    c = _get(session, cid, user)
    sc = resolve_scope(session, user)
    return {"id": c.id, "title": c.title, "scope": c.scope,
            "messages": [{"id": m.id, "role": m.role, "content": m.content,
                          "citations": live_citations(session, m.citations, sc)} for m in c.messages]}


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    session.delete(_get(session, cid, user))
    session.commit()
    return Response(status_code=204)
