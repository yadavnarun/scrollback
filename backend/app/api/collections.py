"""The owner's collections: create/rename/delete, and which collections an item is in."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.db import get_session
from app.models import Collection, Reel, ReelCollection
from app.learning import collection_outcome, record  # self-learning signals

FILED = ("user", "auto")  # auto = filed by the AI once the owner trusted it; one tap undoes it

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


def collection_refs(r: Reel) -> list[dict]:
    links = sorted(r.collection_links, key=lambda l: (l.collection.position, l.collection.name))
    return [{"id": l.collection_id, "name": l.collection.name, "source": l.source} for l in links]


@router.get("/collections")
def list_collections(session: Session = Depends(get_session)):
    counts = dict(session.execute(select(ReelCollection.collection_id, func.count())
                                  .where(ReelCollection.source.in_(FILED)).group_by(ReelCollection.collection_id)).all())
    suggested = dict(session.execute(select(ReelCollection.collection_id, func.count())
                                     .where(ReelCollection.source == "ai").group_by(ReelCollection.collection_id)).all())
    rows = session.scalars(select(Collection).order_by(Collection.position, Collection.name)).all()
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
def create_collection(body: CollectionIn, session: Session = Depends(get_session)):
    pos = (session.scalar(select(func.max(Collection.position))) or 0) + 1
    c = Collection(name=_clean_name(body.name), description=(body.description or "").strip() or None, position=pos)
    session.add(c)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="You already have a collection with that name")
    return {"id": c.id, "name": c.name, "description": c.description, "count": 0, "suggested": 0}


@router.patch("/collections/{cid}")
def update_collection(cid: int, body: CollectionIn, session: Session = Depends(get_session)):
    c = session.get(Collection, cid)
    if c is None:
        raise HTTPException(status_code=404, detail="Collection not found")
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
def delete_collection(cid: int, session: Session = Depends(get_session)):
    """Removes the collection only; its items stay in the library."""
    c = session.get(Collection, cid)
    if c is not None:
        session.delete(c)
        session.commit()


class ReelCollectionsIn(BaseModel):
    ids: list[int]


@router.put("/reels/{reel_id}/collections")
def set_reel_collections(reel_id: int, body: ReelCollectionsIn, session: Session = Depends(get_session)):
    """The owner's choice: exactly these collections. Clears AI suggestions and stops new ones for this item."""
    r = session.get(Reel, reel_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Item not found")
    ids = set(session.scalars(select(Collection.id).where(Collection.id.in_(body.ids))))
    record(session, "collections_set", reel_id=reel_id, **collection_outcome(session, r, ids))
    session.execute(delete(ReelCollection).where(ReelCollection.reel_id == reel_id))
    session.add_all(ReelCollection(reel_id=reel_id, collection_id=i, source="user") for i in ids)
    r.features = {**(r.features or {}), "collections_set": True}
    session.commit()
    session.refresh(r)
    return {"collections": collection_refs(r)}
