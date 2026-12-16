"""Bulk import (app/importer.py, docs/importing.md): preview the links in a paste or an export file, queue them,
follow the progress, pause / resume / cancel, and "understand" quick-imported items later.

Permissions are a single share's: any signed-in user, saving into vaults where they are an editor or owner. An
import record is visible only to the user who made it (404 for anyone else, so ids can't be probed)."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import importer
from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session
from app.import_parsers import Found, ImportFormatError, parse_bytes, parse_text
from app.models import Import, User
from app.storage import Storage

router = APIRouter(prefix="/api/imports", dependencies=[Depends(require_auth)])


def _get(session: Session, import_id: int, user: User) -> Import:
    imp = session.get(Import, import_id)
    if imp is None or imp.user_id != user.id:
        raise HTTPException(status_code=404, detail="Import not found")
    return imp


@router.post("/preview", status_code=201)
def preview(file: UploadFile | None = File(None), text: str | None = Form(None), user: User = Depends(current_user),
            session: Session = Depends(get_session)):
    """Find the links in `text` (pasted; YouTube playlist links are expanded) and/or an uploaded export `file`
    (bookmarks HTML, Pocket/Raindrop/Readwise/any CSV with a url column, Instagram saved_posts.json/.html, Google
    Takeout playlist CSV, or a zip of one of those). Nothing is queued yet: the answer is a draft import with counts
    by kind and state, what was skipped, and the AI-call estimate. Sync on purpose: playlists are listed with yt-dlp."""
    settings = get_settings()
    found = Found()
    filename = None
    try:
        if file is not None and file.filename is not None:
            data = file.file.read(importer.MAX_UPLOAD + 1)
            if len(data) > importer.MAX_UPLOAD:
                raise HTTPException(status_code=413, detail=f"That file is over {importer.MAX_UPLOAD // (1024 * 1024)} MB. "
                                                            "Export only the part you need (e.g. Instagram › Saved, JSON) "
                                                            "and try again.")
            if data:
                found = parse_bytes(data, file.filename)
                filename = file.filename
        if text and text.strip():
            pasted = parse_text(text)
            if found.links:
                for link in pasted.links:
                    found.add(link)
            else:
                found = pasted
        if not (file is not None and file.filename) and not (text and text.strip()):
            raise HTTPException(status_code=422, detail="Paste some links or choose an export file.")
        found = importer.expand_playlists(found, Storage(settings.data_dir).root)
        imp = importer.preview(session, user, found, filename, settings)
    except ImportFormatError as e:
        raise HTTPException(status_code=422, detail=str(e))
    session.commit()
    return importer.describe(session, user, imp, settings)


class StartIn(BaseModel):
    kinds: list[str] | None = None          # which kinds to import (default: all found)
    vaults: list[int | str] | None = None   # vault ids or names; default: the personal vault
    mode: Literal["full", "quick"] = "full"


@router.post("/{import_id}/start")
def start(import_id: int, body: StartIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    imp = _get(session, import_id, user)
    return importer.start(session, user, imp, body.kinds, body.vaults, body.mode, get_settings())


@router.get("")
def list_imports(user: User = Depends(current_user), session: Session = Depends(get_session)):
    rows = session.scalars(select(Import).where(Import.user_id == user.id, Import.status != "draft")
                           .order_by(Import.id.desc()).limit(20)).all()
    return {"imports": [importer.progress(session, imp) for imp in rows], "cap": importer.MAX_PER_IMPORT,
            "max_upload_mb": importer.MAX_UPLOAD // (1024 * 1024)}


@router.get("/{import_id}")
def get_import(import_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    imp = _get(session, import_id, user)
    if imp.status == "draft":
        return importer.describe(session, user, imp, get_settings())
    return importer.progress(session, imp)


@router.post("/{import_id}/pause")
def pause(import_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return importer.pause(session, _get(session, import_id, user))


@router.post("/{import_id}/resume")
def resume(import_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return importer.resume(session, _get(session, import_id, user))


@router.post("/{import_id}/cancel")
def cancel(import_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return importer.cancel(session, _get(session, import_id, user))


@router.post("/{import_id}/understand")
def understand(import_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Quick-imported items of this import: run the rest of the pipeline (notes, checks, connections) at import
    priority."""
    imp = _get(session, import_id, user)
    n = importer.understand_import(session, imp, get_settings())
    return {"queued": n} | importer.progress(session, imp)


@router.post("/items/{reel_id}/understand")
def understand_item(reel_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """One quick-imported item, now (normal priority: someone is looking at it). Editors and owners of a vault
    holding it, as for Retry."""
    from app.vaults import writable_reel

    reel = writable_reel(session, user.id, reel_id)
    if not importer.queue_understanding(session, reel, get_settings(), priority=None):
        raise HTTPException(status_code=409, detail="This item is already understood, or still being fetched.")
    session.commit()
    return {"id": reel.id, "status": reel.status}
