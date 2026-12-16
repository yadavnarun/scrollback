from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.citations import live_citations
from app.creators import creator_items
from app.db import get_session
from app.models import Creator, User
from app.vaults import resolve_scope

router = APIRouter(prefix="/api/creators", dependencies=[Depends(require_auth)])
MIN_POSTS_TO_ANALYSE = 3  # "what works" compares posts: with fewer it's an AI call that says "send more posts"


def _get(session: Session, cid: int, user: User) -> Creator:
    """The creator, if the user has a save of theirs, follows them, or is the instance owner."""
    c = session.get(Creator, cid)
    if c is None or not (user.role == "owner" or c.followed_by_id == user.id
                         or creator_items(session, cid, resolve_scope(session, user))):
        raise HTTPException(status_code=404, detail="Creator not found")
    return c


@router.get("/{cid}")
def detail(cid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """The creator's page over the user's visible saves. The stored analysis (written over every save of theirs on
    the server) is shown only when the user can see every save it cites."""
    c = _get(session, cid, user)
    sc = resolve_scope(session, user)
    items = creator_items(session, c.id, sc)
    cites = [x for x in (c.analysis_citations or []) if isinstance(x, dict)]
    live = live_citations(session, cites, sc)
    analysis_ok = len(live) == len(live_citations(session, cites))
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
            "analysis": c.analysis if analysis_ok else None, "analysis_citations": live if analysis_ok else [],
            "analysis_at": c.analysis_at.isoformat() if c.analysis_at and analysis_ok else None}


class Follow(BaseModel):
    on: bool


@router.post("/{cid}/follow")
def follow(cid: int, body: Follow, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Follow / unfollow (one follow per creator on the server: new posts go to the follower's personal vault).
    Following a creator nobody follows makes you the follower (as sharing their profile does); only the follower (or
    the instance owner) can stop someone else's follow."""
    from datetime import datetime, timezone

    from app.vaults import instance_owner_id

    c = _get(session, cid, user)
    if body.on:
        if not c.followed:  # a fresh follow: new posts go to this user's personal vault, from now on
            c.followed, c.followed_at, c.followed_by_id = True, datetime.now(timezone.utc), user.id
    elif c.followed:
        follower = c.followed_by_id or instance_owner_id(session)
        if follower != user.id and user.role != "owner":
            raise HTTPException(status_code=403, detail="Someone else follows this creator — only they can unfollow.")
        c.followed = False
    session.commit()
    return {"id": c.id, "followed": c.followed}


@router.post("/{cid}/analyse", status_code=202)
def analyse(cid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    from app import jobs

    _get(session, cid, user)
    if len(creator_items(session, cid)) < MIN_POSTS_TO_ANALYSE:
        raise HTTPException(status_code=422, detail=f"Save at least {MIN_POSTS_TO_ANALYSE} of this creator's posts "
                                                    "first — there's nothing to compare yet.")
    jobs.enqueue(session, None, kind=f"creator_analysis:{cid}")
    session.commit()
    return {"queued": True}
