import mimetypes
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session
from app.models import Reel, User
from app.vaults import resolve_scope, visible
from sqlalchemy import select
from app.storage import Storage

router = APIRouter(prefix="/media", dependencies=[Depends(require_auth)])
CACHE = {"Cache-Control": "private, max-age=86400"}
KEEP = {"Cache-Control": "private, max-age=31536000, immutable"}  # a versioned address (Reel.thumb_url)


def _file(rel: str | None, headers: dict = CACHE) -> FileResponse:
    path = Storage(get_settings().data_dir).absolute(rel) if rel else None
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", headers=headers)


def _reel(session: Session, user: User, reel_id: int) -> Reel | None:
    """The reel if the user can see it (media of other people's saves is a 404, like a missing file)."""
    return session.scalar(select(Reel).where(Reel.id == reel_id, visible(resolve_scope(session, user))))


@router.get("/{reel_id}/image/{index}")
def image(reel_id: int, index: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    reel = _reel(session, user, reel_id)
    images = (reel.images or []) if reel else []
    return _file(images[index] if 0 <= index < len(images) else None)


@router.get("/{reel_id}/document")
def document(reel_id: int, download: bool = False, user: User = Depends(current_user),
             session: Session = Depends(get_session)):
    """The original document (PDF, DOCX, …) as saved or uploaded; inline unless ?download=1."""
    reel = _reel(session, user, reel_id)
    doc = ((reel.features or {}).get("document") or {}) if reel else {}
    path = Storage(get_settings().data_dir).absolute(doc["path"]) if doc.get("path") else None
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    name = doc.get("filename") or f"document{path.suffix}"
    if not name.lower().endswith(path.suffix.lower()):
        name += path.suffix
    return FileResponse(path, media_type=doc.get("mime") or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                        filename=name, content_disposition_type="attachment" if download else "inline",
                        headers={**CACHE, "X-Content-Type-Options": "nosniff"})


@router.get("/{reel_id}/{kind}")
def media(reel_id: int, kind: Literal["video", "thumb"], v: int | None = None, user: User = Depends(current_user),
          session: Session = Depends(get_session)):
    reel = _reel(session, user, reel_id)
    if kind == "thumb":
        return _file(reel.thumb_path if reel else None, KEEP if v else CACHE)
    return _file(reel.video_path if reel else None)
