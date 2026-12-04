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


def _file(rel: str | None) -> FileResponse:
    path = Storage(get_settings().data_dir).absolute(rel) if rel else None
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", headers=CACHE)


def _reel(session: Session, user: User, reel_id: int) -> Reel | None:
    """The reel if the user can see it (media of other people's saves is a 404, like a missing file)."""
    return session.scalar(select(Reel).where(Reel.id == reel_id, visible(resolve_scope(session, user))))


@router.get("/{reel_id}/image/{index}")
def image(reel_id: int, index: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    reel = _reel(session, user, reel_id)
    images = (reel.images or []) if reel else []
    return _file(images[index] if 0 <= index < len(images) else None)


@router.get("/{reel_id}/{kind}")
def media(reel_id: int, kind: Literal["video", "thumb"], user: User = Depends(current_user),
          session: Session = Depends(get_session)):
    reel = _reel(session, user, reel_id)
    return _file((reel.video_path if kind == "video" else reel.thumb_path) if reel else None)
