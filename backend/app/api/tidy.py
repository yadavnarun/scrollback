from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.db import get_session
from app.models import Topic, TopicSuggestion

# Topic merges reshape everyone's shelves: the instance owner's call.
router = APIRouter(prefix="/api/topic-suggestions", dependencies=[Depends(require_owner)])


@router.get("")
def pending(session: Session = Depends(get_session)):
    rows = session.scalars(select(TopicSuggestion).where(TopicSuggestion.status == "pending")
                           .order_by(TopicSuggestion.id)).all()
    out = []
    for s in rows:
        a, b = session.get(Topic, s.from_id), session.get(Topic, s.into_id)
        if a and b:
            out.append({"id": s.id, "from_id": a.id, "from_name": a.name, "into_id": b.id, "into_name": b.name,
                        "reason": s.reason})
    return out


@router.post("/run", status_code=202)
def run_now(session: Session = Depends(get_session)):
    from app import jobs

    jobs.enqueue(session, None, kind="suggest_merges")
    session.commit()
    return {"queued": True}


class Act(BaseModel):
    action: Literal["accept", "dismiss"]


@router.post("/{sid}")
def act(sid: int, body: Act, session: Session = Depends(get_session)):
    s = session.get(TopicSuggestion, sid)
    if s is None or s.status != "pending":
        raise HTTPException(status_code=404, detail="Suggestion not found")
    if body.action == "accept":
        src, dst = session.get(Topic, s.from_id), session.get(Topic, s.into_id)
        if not src or not dst:
            raise HTTPException(status_code=409, detail="Those topics changed — dismiss this one")
        for reel in list(src.reels):
            if dst not in reel.topics:
                reel.topics.append(dst)
        s.status = "accepted"
        session.flush()
        session.delete(src)
    else:
        s.status = "dismissed"
    session.commit()
    return {"id": sid, "status": "accepted" if body.action == "accept" else "dismissed"}
