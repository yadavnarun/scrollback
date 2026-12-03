from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.db import get_session
from app.models import Topic, reel_topics

router = APIRouter(prefix="/api/topics", dependencies=[Depends(require_auth)])


def _out(t: Topic, count: int | None = None) -> dict:
    return {"id": t.id, "name": t.name, "description": t.description, "count": count}


@router.get("")
def list_topics(session: Session = Depends(get_session)):
    rows = session.execute(
        select(Topic, func.count(reel_topics.c.reel_id))
        .outerjoin(reel_topics, reel_topics.c.topic_id == Topic.id)
        .group_by(Topic.id).order_by(func.count(reel_topics.c.reel_id).desc(), Topic.name)
    ).all()
    return [_out(t, c) for t, c in rows]


@router.get("/{topic_id}")
def get_topic(topic_id: int, session: Session = Depends(get_session)):
    from app.synthesis import _ready_count

    t = _get(session, topic_id)
    count = _ready_count(session, t.id)
    from app.citations import live_citations

    return _out(t, count) | {"synthesis": t.synthesis, "synthesis_citations": live_citations(session, t.synthesis_citations),
                             "synthesis_at": t.synthesis_at.isoformat() if t.synthesis_at else None,
                             "new_since_synthesis": max(0, count - (t.synthesis_item_count or 0)) if t.synthesis else count}


@router.post("/{topic_id}/synthesize", status_code=202)
def request_synthesis(topic_id: int, session: Session = Depends(get_session)):
    from app import jobs

    _get(session, topic_id)
    jobs.enqueue(session, None, kind=f"synthesize_topic:{topic_id}")
    session.commit()
    return {"queued": True}


def _get(session: Session, topic_id: int) -> Topic:
    t = session.get(Topic, topic_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    return t


class Rename(BaseModel):
    name: str


@router.patch("/{topic_id}")
def rename(topic_id: int, body: Rename, session: Session = Depends(get_session)):
    t = _get(session, topic_id)
    name = body.name.strip()[:80]
    if not name:
        raise HTTPException(status_code=422, detail="Name can't be empty")
    clash = session.scalar(select(Topic).where(func.lower(Topic.name) == name.lower(), Topic.id != t.id))
    if clash:
        raise HTTPException(status_code=409, detail=f"A topic called {clash.name} already exists — merge instead")
    t.name = name
    session.commit()
    return _out(t)


class Merge(BaseModel):
    into_id: int


@router.post("/{topic_id}/merge")
def merge(topic_id: int, body: Merge, session: Session = Depends(get_session)):
    src, dst = _get(session, topic_id), _get(session, body.into_id)
    if src.id == dst.id:
        raise HTTPException(status_code=422, detail="Pick a different topic")
    for reel in list(src.reels):
        if dst not in reel.topics:
            reel.topics.append(dst)
    session.delete(src)
    session.commit()
    return _out(dst)


@router.delete("/{topic_id}", status_code=204)
def delete_topic(topic_id: int, session: Session = Depends(get_session)):
    """Remove the shelf only: its items stay in the library, just without this topic."""
    session.delete(_get(session, topic_id))
    session.commit()
