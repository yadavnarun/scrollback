"""Each user's own collections: create/rename/delete, and which of their collections an item is in."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.db import get_session
from app.models import Collection, Reel, ReelCollection, User
from app.vaults import get_visible_reel, resolve_scope, visible
from app.learning import collection_outcome, record  # self-learning signals

FILED = ("user", "auto")  # auto = filed by the AI once the owner trusted it; one tap undoes it

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


def collection_refs(r: Reel, user_id: int | None = None) -> list[dict]:
    """The item's collections that belong to `user_id` (collections are personal)."""
    links = sorted((l for l in r.collection_links if l.collection.user_id == user_id),
                   key=lambda l: (l.collection.position, l.collection.name))
    return [{"id": l.collection_id, "name": l.collection.name, "source": l.source} for l in links]


def _mine(session: Session, user: User, cid: int) -> Collection:
    c = session.get(Collection, cid)
    if c is None or c.user_id != user.id:
        raise HTTPException(status_code=404, detail="Collection not found")
    return c


@router.get("/collections")
def list_collections(user: User = Depends(current_user), session: Session = Depends(get_session)):
    seen = visible(resolve_scope(session, user), ReelCollection.reel_id)
    counts = dict(session.execute(select(ReelCollection.collection_id, func.count())
                                  .where(ReelCollection.source.in_(FILED), seen).group_by(ReelCollection.collection_id)).all())
    suggested = dict(session.execute(select(ReelCollection.collection_id, func.count())
                                     .where(ReelCollection.source == "ai", seen).group_by(ReelCollection.collection_id)).all())
    rows = session.scalars(select(Collection).where(Collection.user_id == user.id)
                           .order_by(Collection.position, Collection.name)).all()
    return [{"id": c.id, "name": c.name, "description": c.description, "count": counts.get(c.id, 0),
             "suggested": suggested.get(c.id, 0)} for c in rows]


class CollectionIn(BaseModel):
    name: str
    description: str | None = None


def _clean_name(name: str) -> str:
    name = " ".join(name.split())[:60]
    if not name:
        raise HTTPException(status_code=422, detail="Give the collection a name")
    return name


@router.post("/collections", status_code=201)
def create_collection(body: CollectionIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    pos = (session.scalar(select(func.max(Collection.position)).where(Collection.user_id == user.id)) or 0) + 1
    c = Collection(user_id=user.id, name=_clean_name(body.name), description=(body.description or "").strip() or None,
                   position=pos)
    session.add(c)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="You already have a collection with that name")
    return {"id": c.id, "name": c.name, "description": c.description, "count": 0, "suggested": 0}


@router.patch("/collections/{cid}")
def update_collection(cid: int, body: CollectionIn, user: User = Depends(current_user),
                      session: Session = Depends(get_session)):
    c = _mine(session, user, cid)
    c.name = _clean_name(body.name)
    if body.description is not None:
        c.description = body.description.strip() or None
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="You already have a collection with that name")
    return {"id": c.id, "name": c.name, "description": c.description}


@router.delete("/collections/{cid}", status_code=204)
def delete_collection(cid: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Removes the collection only; its items stay in the library."""
    c = session.get(Collection, cid)
    if c is not None and c.user_id == user.id:
        session.delete(c)
        session.commit()


class ReelCollectionsIn(BaseModel):
    ids: list[int]


@router.put("/reels/{reel_id}/collections")
def set_reel_collections(reel_id: int, body: ReelCollectionsIn, user: User = Depends(current_user),
                         session: Session = Depends(get_session)):
    """The user's choice: exactly these of their collections. Clears AI suggestions (in their collections) and stops
    new ones for this item. Other members' collections are untouched."""
    r = get_visible_reel(session, resolve_scope(session, user), reel_id, "Item")
    ids = set(session.scalars(select(Collection.id).where(Collection.id.in_(body.ids), Collection.user_id == user.id)))
    record(session, "collections_set", user_id=user.id, reel_id=reel_id,
           **collection_outcome(session, r, ids, user.id))
    mine = select(Collection.id).where(Collection.user_id == user.id)
    session.execute(delete(ReelCollection).where(ReelCollection.reel_id == reel_id,
                                                 ReelCollection.collection_id.in_(mine)))
    session.add_all(ReelCollection(reel_id=reel_id, collection_id=i, source="user") for i in ids)
    done = set((r.features or {}).get("collections_set_by") or [])
    r.features = {**(r.features or {}), "collections_set_by": sorted(done | {user.id})}
    session.commit()
    session.refresh(r)
    return {"collections": collection_refs(r, user.id)}
