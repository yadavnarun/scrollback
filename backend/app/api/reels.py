import base64
import hashlib
import shutil
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.orm import Session

from app.api.schemas import reel_card, reel_detail
from app.config import get_settings
from app.models import ReelLink, Topic, ReelCollection
from app.pipeline.steps import reprocess_all, retry_reel
from app.storage import Storage

from app import jobs
from app.auth import require_auth
from app.db import get_session
from app.instagram import UnsupportedUrl
from app.sources import parse_source
from app.models import Reel
from app.learning import record  # self-learning signals

router = APIRouter(prefix="/api/reels", dependencies=[Depends(require_auth)])


_KIND_NAME = {"instagram": "Instagram", "youtube": "YouTube", "x": "X", "reddit": "Reddit", "hn": "Hacker News",
              "web": "web page", "image": "image", "video": "video", "note": "saved answer", "creator": "creator"}


def _check_source_enabled(kind: str) -> None:
    if not get_settings().source_enabled(kind):
        raise HTTPException(status_code=422, detail=f"Saving {_KIND_NAME.get(kind, kind)} links is turned off "
                                                    f"(sources.{kind}.enabled in Settings › Pipeline).")


class ShareIn(BaseModel):
    text: str
    note: str | None = None


def _existing(session: Session, key: str) -> Reel | None:
    return session.scalar(select(Reel).where(Reel.source_key == key))


def _created(session: Session, reel: Reel) -> dict:
    session.add(reel)
    session.flush()
    jobs.enqueue(session, reel.id)
    session.commit()
    return {"id": reel.id, "status": reel.status, "duplicate": False, "previous_status": None, "retried": False}


def _duplicate(session: Session, reel: Reel, note: str | None, response: Response) -> dict:
    """Already saved. `previous_status` is the item's status before this share; `retried` is true only when that
    was "failed" and this share started it again (status is then "queued"). A duplicate of an item that is still
    queued/processing is NOT a retry: status stays as it was and retried is false."""
    if note and not reel.note:
        reel.note = note
        session.commit()
    previous = reel.status
    retried = previous == "failed"
    if retried:  # sharing it again means "try again"
        retry_reel(session, reel.id)
    response.status_code = 200
    return {"id": reel.id, "status": reel.status, "duplicate": True, "previous_status": previous, "retried": retried}


@router.post("", status_code=201)
def share(body: ShareIn, response: Response, session: Session = Depends(get_session)):
    try:
        parsed = parse_source(body.text)
    except UnsupportedUrl as e:
        raise HTTPException(status_code=422, detail=str(e))
    _check_source_enabled(parsed.kind)
    note = (body.note or "").strip() or None
    if parsed.kind == "creator":
        return _follow_from_share(session, parsed, response)
    if existing := _existing(session, parsed.key):
        return _duplicate(session, existing, note, response)
    return _created(session, Reel(kind=parsed.kind, source_key=parsed.key, url=parsed.url, note=note,
                                  status="queued", current_step="fetch"))


def resolve_youtube_handle(url: str) -> str | None:
    """The channel's @handle, so followed channels match the creator recorded on their videos."""
    try:
        import yt_dlp

        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": 1}) as y:
            info = y.extract_info(url.rstrip("/") + "/videos", download=False)
        h = (info.get("uploader_id") or info.get("channel") or "").lstrip("@").lower()
        return h or None
    except Exception:  # noqa: BLE001
        return None


def _follow_from_share(session: Session, parsed, response: Response) -> dict:
    """Sharing a profile/channel means 'follow this creator'."""
    from datetime import datetime, timezone

    from app.models import Creator

    _, platform, handle = parsed.key.split(":", 2)
    if platform == "youtube" and "/@" not in parsed.url:
        handle = resolve_youtube_handle(parsed.url) or handle  # /channel/UC…, /c/…, /user/… → @handle
    c = session.scalar(select(Creator).where(Creator.platform == platform, Creator.handle == handle))
    already = bool(c and c.followed)
    if c is None:
        c = Creator(platform=platform, handle=handle, profile_url=parsed.url)
        session.add(c)
    if not c.followed:
        c.followed, c.followed_at = True, datetime.now(timezone.utc)
    if not c.profile_url:
        c.profile_url = parsed.url
    session.commit()
    response.status_code = 200
    return {"followed_creator": {"id": c.id, "handle": c.handle, "platform": c.platform}, "duplicate": already,
            "status": "following", "previous_status": None, "retried": False}


IMAGE_TYPES = {"image/png": ".png", "image/apng": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
               "image/gif": ".gif", "image/heic": ".heic", "image/heif": ".heif"}
VIDEO_TYPES = {"video/mp4": ".mp4", "video/x-m4v": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
               "video/3gpp": ".3gp", "video/x-matroska": ".mkv"}
MAX_IMAGE = 25 * 1024 * 1024
MAX_VIDEO = 95 * 1024 * 1024  # Cloudflare's free plan rejects request bodies over 100 MB
NOT_MEDIA = ("That file isn't an image or a video Scrollback can read. Upload a screenshot (PNG, JPEG, WebP, HEIC, GIF) "
             "or a screen recording (MP4, MOV, WebM).")


def sniff(head: bytes) -> tuple[str, str] | None:
    """(mime, extension) of an image/video we can process, decided by the file's own bytes — never by the
    client's Content-Type or file name (curl and some Android share targets send application/octet-stream, and a
    wrong type would make a junk item)."""
    import filetype

    kind = filetype.guess(head)
    if kind is None:
        return None
    ext = IMAGE_TYPES.get(kind.mime) or VIDEO_TYPES.get(kind.mime)
    return (kind.mime, ext) if ext else None


def _image_opens(path) -> bool:
    from PIL import Image

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:  # noqa: BLE001 — truncated/corrupt: not an image we can read
        return False


@router.post("/upload", status_code=201)
async def upload(response: Response, file: UploadFile = File(...), note: str | None = Form(None),
                 session: Session = Depends(get_session)):
    """A screenshot/image, or a screen recording of something that couldn't be downloaded. The type comes from the
    bytes (see `sniff`); anything else is refused with 415 before an item is made."""
    storage = Storage(get_settings().data_dir)
    first = await file.read(1024 * 1024)
    found = sniff(first)
    if not first or found is None:
        raise HTTPException(status_code=415, detail=NOT_MEDIA)
    mime, ext = found
    is_video = mime in VIDEO_TYPES
    _check_source_enabled("video" if is_video else "image")
    limit = MAX_VIDEO if is_video else MAX_IMAGE
    tmp = storage.root / "uploads" / f"incoming-{uuid.uuid4().hex}{ext}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as out:
            chunk = first
            while chunk:
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail=f"That file is too large (max {limit // 1024 // 1024} MB).")
                digest.update(chunk)
                out.write(chunk)
                chunk = await file.read(1024 * 1024)
        if not is_video and not _image_opens(tmp):
            raise HTTPException(status_code=415, detail="That image is damaged or incomplete, so it can't be read. "
                                                        "Try saving the screenshot again.")
        key = ("vid:" if is_video else "img:") + digest.hexdigest()
        note = (note or "").strip() or None
        if existing := _existing(session, key):
            return _duplicate(session, existing, note, response)
        link = None
        if note:
            try:
                link = parse_source(note).url
            except UnsupportedUrl:
                pass
        reel = Reel(kind="video" if is_video else "image", source_key=key, url=link, note=note, status="queued",
                    current_step="fetch", source_title=(file.filename or None))
        session.add(reel)
        session.flush()
        dest = storage.reel_dir(reel.id) / f"upload{ext}"
        shutil.move(tmp, dest)
        if is_video:
            reel.video_path = storage.relative(dest)
        else:
            reel.images = [storage.relative(dest)]
        return _created(session, reel)
    finally:
        tmp.unlink(missing_ok=True)


def _encode_cursor(r: Reel) -> str:
    return base64.urlsafe_b64encode(f"{r.created_at.isoformat()}|{r.id}".encode()).decode()


def _decode_cursor(c: str) -> tuple[datetime, int]:
    ts, _, rid = base64.urlsafe_b64decode(c.encode()).decode().partition("|")
    return datetime.fromisoformat(ts), int(rid)


@router.get("")
def list_reels(topic_id: int | None = None, status: str | None = None, kind: str | None = None,
               creator_id: int | None = None, tag: str | None = None, technique: str | None = None,
               collection_id: int | None = None, from_: date | None = Query(None, alias="from"),
               to: date | None = None, cursor: str | None = None, limit: int = 50, offset: int = 0,
               session: Session = Depends(get_session)):
    q = select(Reel)
    if topic_id is not None:
        q = q.where(Reel.topics.any(Topic.id == topic_id))
    if status:
        q = q.where(Reel.status == status)
    if kind:
        q = q.where(Reel.kind == kind)
    if creator_id is not None:
        q = q.where(Reel.creator_id == creator_id)
    if tag:
        q = q.where(Reel.tags.contains([tag]))
    if collection_id is not None:
        q = q.where(Reel.collection_links.any((ReelCollection.collection_id == collection_id) & (ReelCollection.source.in_(("user", "auto")))))
    if technique:
        q = q.where(Reel.features.contains({"craft": {"style_tags": [technique]}}))
    tz = ZoneInfo(get_settings().timezone)
    if from_:
        q = q.where(Reel.created_at >= datetime.combine(from_, time.min, tzinfo=tz))
    if to:
        q = q.where(Reel.created_at < datetime.combine(to + timedelta(days=1), time.min, tzinfo=tz))
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    if cursor:
        try:
            ts, rid = _decode_cursor(cursor)
        except ValueError:
            raise HTTPException(status_code=422, detail="Bad cursor")
        q = q.where(tuple_(Reel.created_at, Reel.id) < tuple_(ts, rid))
    limit = max(1, min(limit, 200))
    rows = session.scalars(q.order_by(Reel.created_at.desc(), Reel.id.desc()).limit(limit + 1)
                           .offset(0 if cursor else offset)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [reel_card(r) for r in rows], "total": total,
            "next_cursor": _encode_cursor(rows[-1]) if more and rows else None}


@router.get("/{reel_id}/related")
def related(reel_id: int, limit: int = 5, session: Session = Depends(get_session)):
    """Nearest other items by their summary embedding (no AI call)."""
    rows = session.execute(text("""
        WITH me AS (SELECT embedding FROM chunks WHERE reel_id = :id AND kind = 'summary' LIMIT 1)
        SELECT c.reel_id, min(c.embedding <=> (SELECT embedding FROM me)) AS d
        FROM chunks c JOIN reels r ON r.id = c.reel_id AND r.status = 'ready'
        WHERE c.reel_id <> :id AND c.kind IN ('summary', 'insight') AND (SELECT embedding FROM me) IS NOT NULL
        GROUP BY c.reel_id ORDER BY d LIMIT :lim"""), {"id": reel_id, "lim": max(1, min(limit, 20))}).all()
    rows = [r for r in rows if r.d <= get_settings().related_max_distance]
    ids = [x.reel_id for x in rows]
    reels = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_(ids)))}
    reasons: dict[int, str] = {}
    for link in session.scalars(select(ReelLink).where(
            ((ReelLink.reel_id == reel_id) & ReelLink.other_id.in_(ids)) | ((ReelLink.other_id == reel_id) & ReelLink.reel_id.in_(ids)))):
        reasons[link.other_id if link.reel_id == reel_id else link.reel_id] = link.reason
    return {"items": [reel_card(reels[i]) | {"link_reason": reasons.get(i)} for i in ids if i in reels]}


@router.post("/reprocess-all")
def reprocess(from_step: str = "understand", session: Session = Depends(get_session)):
    try:
        return {"queued": reprocess_all(session, from_step)}
    except ValueError:
        raise HTTPException(status_code=422, detail="Unknown step")


def _detail(session: Session, reel: Reel) -> dict:
    # creator_id lets the item page link @handle to the creator page.
    return reel_detail(session, reel) | {"creator_id": reel.creator_id}


def _get(session: Session, reel_id: int) -> Reel:
    reel = session.get(Reel, reel_id)
    if reel is None:
        raise HTTPException(status_code=404, detail="Reel not found")
    return reel


@router.get("/{reel_id}")
def get_reel(reel_id: int, session: Session = Depends(get_session)):
    return _detail(session, _get(session, reel_id))


class ReelPatch(BaseModel):
    note: str | None = None
    tags: list[str] | None = None
    topic_ids: list[int] | None = None


@router.patch("/{reel_id}")
def patch_reel(reel_id: int, body: ReelPatch, session: Session = Depends(get_session)):
    reel = _get(session, reel_id)
    if body.topic_ids is not None:
        old_topics = sorted(t.name for t in reel.topics)  # learning: record from→to
        reel.topics = list(session.scalars(select(Topic).where(Topic.id.in_(body.topic_ids))))
        record(session, "topics_changed", reel_id=reel.id, **{"from": old_topics, "to": sorted(t.name for t in reel.topics)})
        reel.topics_locked = True  # the owner chose these; reprocessing keeps them
    if body.tags is not None:
        reel.tags = [t.strip() for t in body.tags if t.strip()]
    if body.note is not None and body.note != (reel.note or ""):
        reel.note = body.note.strip() or None
        if reel.note:  # learning signal
            record(session, "note_added", reel_id=reel.id, text=reel.note)
        if reel.status == "ready":
            retry_reel(session, reel.id, from_step="index")
    session.commit()
    return _detail(session, reel)


@router.post("/{reel_id}/retry")
def retry(reel_id: int, session: Session = Depends(get_session)):
    _get(session, reel_id)
    reel = retry_reel(session, reel_id)
    return reel_card(reel)


@router.delete("/{reel_id}", status_code=204)
def delete_reel(reel_id: int, session: Session = Depends(get_session)):
    """Delete an item and its files. Topic syntheses and weekly digests that cited it are re-written (queued) or,
    with nothing left to write about, cleared — so no citation points at a missing item."""
    from app.citations import after_reel_deleted, citing

    reel = _get(session, reel_id)
    topic_ids, weeks = citing(session, reel_id)
    session.delete(reel)
    session.flush()
    after_reel_deleted(session, topic_ids, weeks)
    session.commit()
    shutil.rmtree(Storage(get_settings().data_dir).root / "reels" / str(reel_id), ignore_errors=True)
    return Response(status_code=204)
