import json
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ask import AskDeps, LLMAnswerer, LLMPlanner, ask_events
from app.auth import require_auth
from app.citations import live_citations
from app.db import get_session, get_session_factory
from app.deps import get_embedder, get_reranker
from app.models import Conversation

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@lru_cache
def get_ask_deps() -> AskDeps:
    return AskDeps(embedder=get_embedder(), planner=LLMPlanner(), answerer=LLMAnswerer(),
                   reranker=get_reranker())


class Scope(BaseModel):
    topic_ids: list[int] = []
    kinds: list[str] = []


class AskIn(BaseModel):
    question: str
    conversation_id: int | None = None
    scope: Scope | None = None


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask")
def ask(body: AskIn, factory=Depends(get_session_factory)):
    if not body.question.strip():
        raise HTTPException(status_code=422, detail="Ask a question")
    deps = get_ask_deps()

    def gen():
        with factory() as session:
            try:
                scope = body.scope.model_dump() if body.scope else None
                for event, data in ask_events(session, deps, body.conversation_id, body.question, scope):
                    yield _sse(event, data)
            except Exception as e:  # noqa: BLE001
                import logging

                from app.ask import friendly_ask_error

                logging.getLogger("reel.ask").exception("ask failed")
                yield _sse("error", {"message": friendly_ask_error(e)})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/messages/{message_id}/save", status_code=201)
def save_answer(message_id: int, response: Response, session: Session = Depends(get_session)):
    """Keep an Ask answer as a library item: filed, searchable, and its key points join Recall."""
    from app import jobs
    from app.models import Message, Reel

    msg = session.get(Message, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if msg.role != "assistant" or not msg.content.strip():
        raise HTTPException(status_code=422, detail="Only answers can be saved")
    key = f"note:msg:{msg.id}"
    if existing := session.scalar(select(Reel).where(Reel.source_key == key)):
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
    session.flush()
    jobs.enqueue(session, reel.id)
    session.commit()
    return {"id": reel.id, "status": reel.status, "duplicate": False}


@router.get("/conversations")
def conversations(session: Session = Depends(get_session)):
    rows = session.scalars(select(Conversation).order_by(Conversation.created_at.desc(), Conversation.id.desc())
                           .limit(100))
    return [{"id": c.id, "title": c.title, "created_at": c.created_at.isoformat()} for c in rows]


def _get(session, cid) -> Conversation:
    c = session.get(Conversation, cid)
    if c is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return c


@router.get("/conversations/{cid}")
def conversation(cid: int, session: Session = Depends(get_session)):
    c = _get(session, cid)
    return {"id": c.id, "title": c.title,
            "messages": [{"id": m.id, "role": m.role, "content": m.content,
                          "citations": live_citations(session, m.citations)} for m in c.messages]}


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: int, session: Session = Depends(get_session)):
    session.delete(_get(session, cid))
    session.commit()
    return Response(status_code=204)
