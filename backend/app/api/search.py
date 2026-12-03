from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import reel_card
from app.auth import require_auth
from app.db import get_session
from app.deps import get_embedder, get_reranker, get_translator
from app.search_query import interpret_query
from app.models import Reel
from app.search import Filters, hybrid_search

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/search")
def search(q: str = "", kind: list[str] | None = Query(None), topic_id: list[int] | None = Query(None),
           creator_id: int | None = None, session: Session = Depends(get_session)):
    if not q.strip():
        return {"items": []}
    query = interpret_query(q, get_translator())
    hits = hybrid_search(session, get_embedder(), query, limit=30,
                         filters=Filters(kinds=kind, topic_ids=topic_id, creator_id=creator_id), reranker=get_reranker())
    reels = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_([h.reel_id for h in hits])))}
    return {"items": [reel_card(reels[h.reel_id]) | {"snippet": h.snippet, "match": h.chunk_kind}
                      for h in hits if h.reel_id in reels],
            "interpreted_as": query if query != q.strip() else None}
