"""Topics: one shared taxonomy; lists and counts cover the items the user can see in `scope`.

The topic page's "What you know" is per vault: GET /api/topics/{id}?scope=vault:<id> shows that vault's synthesis
(`all` / `personal`: the personal vault's). Renaming, merging and deleting topics change everyone's shelves, so
only the instance owner can."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth, require_owner
from app.db import get_session
from app.models import Reel, Topic, TopicSynthesis, User, reel_topics
from app.vaults import Scope, personal_vault_id, require_role, resolve_scope, visible

router = APIRouter(prefix="/api/topics", dependencies=[Depends(require_auth)])


def _out(t: Topic, count: int | None = None) -> dict:
    return {"id": t.id, "name": t.name, "description": t.description, "count": count}


def _count(session: Session, topic_id: int, sc: Scope) -> int:
    return session.scalar(select(func.count()).select_from(reel_topics).join(Reel, Reel.id == reel_topics.c.reel_id)
                          .where(reel_topics.c.topic_id == topic_id, Reel.status == "ready", visible(sc))) or 0


@router.get("")
def list_topics(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    sc = resolve_scope(session, user, scope)
    n = func.count(Reel.id)
    rows = session.execute(
        select(Topic, n)
        .outerjoin(reel_topics, reel_topics.c.topic_id == Topic.id)
        .outerjoin(Reel, (Reel.id == reel_topics.c.reel_id) & visible(sc))
        .group_by(Topic.id).order_by(n.desc(), Topic.name)
    ).all()
    # Topics with nothing visible in scope are hidden (their names come from other people's saves); the instance
    # owner still sees empty shelves in the whole-library view, as before.
    keep_empty = user.role == "owner" and sc.kind == "all"
    return [_out(t, c) for t, c in rows if c or keep_empty]


def _visible_topic(session: Session, topic_id: int, sc: Scope, user: User) -> Topic:
    t = session.get(Topic, topic_id)
    if t is None or (user.role != "owner" and not _count_any(session, topic_id, resolve_scope(session, user))):
        raise HTTPException(status_code=404, detail="Topic not found")
    return t


def _count_any(session: Session, topic_id: int, sc: Scope) -> int:
    return session.scalar(select(func.count()).select_from(reel_topics).join(Reel, Reel.id == reel_topics.c.reel_id)
                          .where(reel_topics.c.topic_id == topic_id, visible(sc))) or 0


@router.get("/{topic_id}")
def get_topic(topic_id: int, scope: str = "all", user: User = Depends(current_user),
              session: Session = Depends(get_session)):
    from app.citations import live_citations

    sc = resolve_scope(session, user, scope)
    t = _visible_topic(session, topic_id, sc, user)
    vault_id = sc.vault_id or personal_vault_id(session, user.id)
    count = _count(session, t.id, sc)
    vault_count = count if sc.vault_id else _count(session, t.id, resolve_scope(session, user, f"vault:{vault_id}"))
    ts = session.get(TopicSynthesis, (t.id, vault_id))
    return _out(t, count) | {
        "synthesis_vault_id": vault_id,
        "synthesis": ts.markdown if ts else None,
        "synthesis_citations": live_citations(session, ts.citations, sc) if ts else [],
        "synthesis_at": ts.built_at.isoformat() if ts and ts.built_at else None,
        "new_since_synthesis": max(0, vault_count - (ts.item_count or 0)) if ts else vault_count}


@router.post("/{topic_id}/synthesize", status_code=202)
def request_synthesis(topic_id: int, vault_id: int | None = None, user: User = Depends(current_user),
                      session: Session = Depends(get_session)):
    """(Re)write "What you know" for the topic in a vault (default: the personal vault). Any member may ask."""
    from app import jobs
    from app.synthesis import synthesis_kind

    vault_id = vault_id or personal_vault_id(session, user.id)
    require_role(session, user.id, vault_id, "viewer")
    _visible_topic(session, topic_id, resolve_scope(session, user), user)
    jobs.enqueue(session, None, kind=synthesis_kind(topic_id, vault_id))
    session.commit()
    return {"queued": True, "vault_id": vault_id}


def _get(session: Session, topic_id: int) -> Topic:
    t = session.get(Topic, topic_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    return t


class Rename(BaseModel):
    name: str


@router.patch("/{topic_id}")
def rename(topic_id: int, body: Rename, owner: User = Depends(require_owner), session: Session = Depends(get_session)):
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
def merge(topic_id: int, body: Merge, owner: User = Depends(require_owner), session: Session = Depends(get_session)):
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
def delete_topic(topic_id: int, owner: User = Depends(require_owner), session: Session = Depends(get_session)):
    """Remove the shelf only: its items stay in the library, just without this topic."""
    session.delete(_get(session, topic_id))
    session.commit()
