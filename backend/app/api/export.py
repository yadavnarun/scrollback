"""Export the library (what the user can see in `scope`) as an Obsidian vault (app.obsidian: Items/, Deeper/,
Themes/, Topics/, Names/, Digests/, Media/, Pending.md, Scrollback.md), as a zip or into the synced folder.
The zip is written to a temporary file and streamed (uploads can be large), then deleted."""
import os
import tempfile
import zipfile
from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.auth import current_user, require_auth, require_owner
from app.config import get_settings
from app.db import get_session
from app.models import Reel, User
from app.vaults import personal_vault_id, resolve_scope, visible
from app.storage import Storage

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


from app.obsidian import _media_files, build_vault, pending_note, safe_name  # noqa: F401 — re-exported for callers


@router.post("/export/obsidian-sync")
def obsidian_sync(owner: User = Depends(require_owner), session: Session = Depends(get_session)):
    """Sync the Obsidian folder now (owner; `export.obsidian_dir` must be set)."""
    from fastapi import HTTPException

    from app.obsidian import sync_obsidian

    res = sync_obsidian(session)
    if res is None:
        raise HTTPException(status_code=409, detail="Set an Obsidian folder first (Settings › Pipeline › Obsidian).")
    return res


@router.get("/export.zip")
def export_zip(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Everything the user can see in `scope`, with their own notes and collections; topic syntheses and digests of
    the personal vault (or of the scope's vault)."""
    sc = resolve_scope(session, user, scope)
    vault_id = sc.vault_id or personal_vault_id(session, user.id)
    storage = Storage(get_settings().data_dir)
    everything = session.scalars(select(Reel).where(visible(sc)).order_by(Reel.created_at)).all()
    v = build_vault(session, user.id, list(everything), vault_id, storage)
    fd, tmp = tempfile.mkstemp(prefix="scrollback-export-", suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, f in v.files.items():
            z.write(f, arc, compress_type=zipfile.ZIP_STORED)  # images/videos are already compressed
        for path, md in v.notes.items():
            z.writestr(path, md)
    stamp = datetime.now().strftime("%Y-%m-%d")
    return FileResponse(tmp, media_type="application/zip", filename=f"scrollback-{stamp}.zip",
                        background=BackgroundTask(os.unlink, tmp))
