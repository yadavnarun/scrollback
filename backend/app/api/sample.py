"""The sample library (app.sample): add it to your own library from the welcome steps, remove it from Settings."""
import logging
import threading

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session, get_session_factory
from app.deps import get_embedder
from app.models import User
from app.sample import AlreadyAdded, add_sample_library, embed_pending, remove_sample_library, sample_count

log = logging.getLogger("reel.sample")
router = APIRouter(prefix="/api/sample", dependencies=[Depends(require_auth)])


def embedder_loaded() -> bool:
    """True when this process already has the embedding model in memory (the API loads it at start-up; on a fresh
    install it may still be downloading)."""
    from app.pipeline.index import FastEmbedder
    from app.search_models import embed_model

    return embed_model() in FastEmbedder._models


def _in_background(fn) -> None:
    threading.Thread(target=fn, name="sample-embed", daemon=True).start()


def embed_later(factory) -> None:
    """Embed the sample's chunks once the model is here: waits for its download (the same one the worker's warm-up
    and the API's own warm-up share), then fills in the vectors. Search by words works meanwhile."""
    def run():
        try:
            embedder = get_embedder()
            embedder.embed(["warm up"], kind="query")  # loads it, waiting for the download if need be
            with factory() as s:
                n = embed_pending(s, embedder)
                s.commit()
            log.info("sample library: embedded %s item(s)", n)
        except Exception:  # noqa: BLE001 — the worker's hourly re-index picks them up
            log.exception("sample library: embedding failed")
    _in_background(run)


@router.get("")
def status(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return {"count": sample_count(session, user.id)}


@router.post("")
def add(user: User = Depends(current_user), session: Session = Depends(get_session),
        factory=Depends(get_session_factory)):
    ready = embedder_loaded()
    try:
        ids = add_sample_library(session, user.id, get_settings().data_dir, get_embedder() if ready else None)
    except AlreadyAdded as e:
        raise HTTPException(status_code=409, detail=str(e))
    session.commit()
    if not ready:
        embed_later(factory)
    return {"count": len(ids), "indexing": not ready}


@router.delete("")
def remove(user: User = Depends(current_user), session: Session = Depends(get_session)):
    from app.vaults import discard_files

    ids = remove_sample_library(session, user.id)
    session.commit()
    for rid in ids:
        discard_files(rid)
    return {"removed": len(ids)}
