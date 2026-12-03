from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.citations import live_citations
from app.creators import creator_items
from app.db import get_session
from app.models import Creator

router = APIRouter(prefix="/api/creators", dependencies=[Depends(require_auth)])
MIN_POSTS_TO_ANALYSE = 3  # "what works" compares posts: with fewer it's an AI call that says "send more posts"


def _get(session: Session, cid: int) -> Creator:
    c = session.get(Creator, cid)
    if c is None:
        raise HTTPException(status_code=404, detail="Creator not found")
    return c


@router.get("/{cid}")
def detail(cid: int, session: Session = Depends(get_session)):
    c = _get(session, cid)
    items = creator_items(session, c.id)
    with_views = [i for i in items if i["views"] is not None]
    with_likes = [i for i in items if i["likes"] is not None]
    if with_views:
        top = sorted(with_views, key=lambda i: -i["views"])[:5]
    elif with_likes:  # Instagram gives likes but no views
        top = sorted(with_likes, key=lambda i: -i["likes"])[:5]
    else:
        top = items[:5]
    return {"id": c.id, "handle": c.handle, "name": c.display_name, "platform": c.platform, "url": c.profile_url,
            "followed": c.followed, "followed_at": c.followed_at.isoformat() if c.followed_at else None,
            "last_polled_at": c.last_polled_at.isoformat() if c.last_polled_at else None, "poll_error": c.poll_error,
            "count": len(items), "avg_views": round(sum(i["views"] for i in with_views) / len(with_views)) if with_views else None,
            "top": top, "can_analyse": len(items) >= MIN_POSTS_TO_ANALYSE, "min_posts_to_analyse": MIN_POSTS_TO_ANALYSE,
            "analysis": c.analysis, "analysis_citations": live_citations(session, c.analysis_citations),
            "analysis_at": c.analysis_at.isoformat() if c.analysis_at else None}


class Follow(BaseModel):
    on: bool


@router.post("/{cid}/follow")
def follow(cid: int, body: Follow, session: Session = Depends(get_session)):
    from datetime import datetime, timezone

    c = _get(session, cid)
    c.followed = body.on
    if body.on and not c.followed_at:
        c.followed_at = datetime.now(timezone.utc)
    session.commit()
    return {"id": c.id, "followed": c.followed}


@router.post("/{cid}/analyse", status_code=202)
def analyse(cid: int, session: Session = Depends(get_session)):
    from app import jobs

    _get(session, cid)
    if len(creator_items(session, cid)) < MIN_POSTS_TO_ANALYSE:
        raise HTTPException(status_code=422, detail=f"Save at least {MIN_POSTS_TO_ANALYSE} of this creator's posts "
                                                    "first — there's nothing to compare yet.")
    jobs.enqueue(session, None, kind=f"creator_analysis:{cid}")
    session.commit()
    return {"queued": True}
