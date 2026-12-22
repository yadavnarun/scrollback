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

from app.api.schemas import card_options, reel_card, reel_detail
from app.config import get_settings
from app.models import Collection, ReelLink, Topic, ReelCollection, User, UserNote, VaultItem, VaultMember
from app.pipeline.steps import can_retry, reprocess_all, retry_reel
from app.storage import Storage

from app import jobs
from app.auth import current_user, require_auth, require_owner
from app.db import get_session
from app.instagram import UnsupportedUrl
from app.sources import parse_source
from app.models import Reel
from app.learning import record  # self-learning signals
from app.vaults import (add_to_vaults, discard_files, get_visible_reel, remove_from_vaults, resolve_scope,
                        resolve_vault_refs, visible, visible_ids, visible_params, visible_sql, writable_reel,
                        memberships, at_least)

router = APIRouter(prefix="/api/reels", dependencies=[Depends(require_auth)])


_KIND_NAME = {"instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok", "x": "X", "reddit": "Reddit",
              "hn": "Hacker News", "bluesky": "Bluesky", "web": "web page", "document": "document", "audio": "audio",
              "image": "image", "video": "video", "note": "saved answer", "creator": "creator"}


def _check_source_enabled(kind: str) -> None:
    if not get_settings().source_enabled(kind):
        raise HTTPException(status_code=422, detail=f"Saving {_KIND_NAME.get(kind, kind)} links is turned off "
                                                    f"(sources.{kind}.enabled in Settings › Pipeline).")


class ShareIn(BaseModel):
    text: str
    note: str | None = None
    vaults: list[int | str] | None = None  # vault ids or names; default: the sharer's personal vault


def _existing(session: Session, key: str) -> Reel | None:
    return session.scalar(select(Reel).where(Reel.source_key == key))


def set_note(session: Session, reel: Reel, user_id: int, note: str | None, only_if_empty: bool = False) -> bool:
    """Set (or clear, with None) the user's private note on the item. True if it changed."""
    row = session.get(UserNote, (user_id, reel.id))
    if only_if_empty and row is not None and row.note:
        return False
    if note:
        if row is None:
            reel.user_notes.append(UserNote(user_id=user_id, note=note))
        elif row.note == note:
            return False
        else:
            row.note = note
    elif row is not None:
        reel.user_notes.remove(row)
    else:
        return False
    session.flush()
    return True


def _vault_ids_out(session: Session, reel: Reel, user_id: int) -> list[int]:
    roles = memberships(session, user_id)
    return sorted(vi.vault_id for vi in reel.vault_items if vi.vault_id in roles)


def _created(session: Session, reel: Reel, user: User, vault_ids: list[int], note: str | None) -> dict:
    session.add(reel)
    add_to_vaults(session, reel, vault_ids, user.id)  # in the same flush as the reel: never an item in no vault
    if note:
        set_note(session, reel, user.id, note)
    jobs.enqueue(session, reel.id)
    session.commit()
    return {"id": reel.id, "status": reel.status, "duplicate": False, "previous_status": None, "retried": False,
            "vault_ids": _vault_ids_out(session, reel, user.id)}


def _duplicate(session: Session, reel: Reel, note: str | None, response: Response, user: User,
               vault_ids: list[int]) -> dict:
    """Already on this server (dedupe by source is global). It's put into the requested vaults at once (no
    reprocessing). `duplicate` is true only when the sharer could already see it; for anyone else this is a new
    save that happens to be ready already. `previous_status` is the item's status before this share; `retried` is
    true only when that was "failed" and this share started it again (status is then "queued"). A duplicate of an
    item that is still queued/processing is NOT a retry: status stays as it was and retried is false."""
    from app.review import seed_cards_for
    from app.synthesis import after_items_added

    seen_before = bool(visible_ids(session, resolve_scope(session, user), [reel.id]))
    new = add_to_vaults(session, reel, vault_ids, user.id)
    if note:
        set_note(session, reel, user.id, note, only_if_empty=True)
    if new:
        if not seen_before:
            seed_cards_for(session, reel, user.id)
        after_items_added(session, reel, new)
    session.commit()
    previous = reel.status
    retried = previous == "failed"
    if retried:  # sharing it again means "try again"
        retry_reel(session, reel.id)
    response.status_code = 200 if seen_before else 201
    return {"id": reel.id, "status": reel.status, "duplicate": seen_before, "previous_status": previous,
            "retried": retried, "vault_ids": _vault_ids_out(session, reel, user.id), "added_to": new}


@router.post("", status_code=201)
def share(body: ShareIn, response: Response, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Save a link (or follow a creator by sharing their profile). `vaults`: ids or names of vaults the sharer can
    add to (default: their personal vault)."""
    try:
        parsed = parse_source(body.text)
    except UnsupportedUrl as e:
        raise HTTPException(status_code=422, detail=str(e))
    _check_source_enabled(parsed.kind)
    note = (body.note or "").strip() or None
    if parsed.kind == "creator":
        return _follow_from_share(session, parsed, response, user)
    vault_ids = resolve_vault_refs(session, user.id, body.vaults)
    if existing := _existing(session, parsed.key):
        return _duplicate(session, existing, note, response, user, vault_ids)
    return _created(session, Reel(kind=parsed.kind, source_key=parsed.key, url=parsed.url,
                                  status="queued", current_step="fetch"), user, vault_ids, note)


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


def _follow_from_share(session: Session, parsed, response: Response, user: User) -> dict:
    """Sharing a profile/channel means 'follow this creator'."""
    from datetime import datetime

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
        c.followed, c.followed_at, c.followed_by_id = True, datetime.now(timezone.utc), user.id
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
NOT_MEDIA = ("That file isn't something Scrollback can read. Upload a screenshot (PNG, JPEG, WebP, HEIC, GIF), a screen "
             "recording (MP4, MOV, WebM), a document (PDF, Word, PowerPoint, Excel, EPUB, OpenDocument, RTF, text, "
             "Markdown, CSV, JSON) or an audio file (MP3, M4A, WAV, OGG, FLAC).")
OLD_OFFICE = ("Old Word/Excel/PowerPoint files (.doc, .xls, .ppt) can't be read. Save it as .docx/.xlsx/.pptx or PDF "
              "and upload that instead.")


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


def sniff_upload(head: bytes, filename: str | None, content_type: str | None) -> tuple[str, str, str] | None:
    """(kind, mime, extension) of an upload: image/video by `sniff`; otherwise a document or audio file, judged by
    its bytes first (app.pipeline.documents.classify) — the name and declared type only settle text formats (a .md
    file has no magic bytes) and MP4-family audio (.m4a)."""
    from app.pipeline import documents as docs

    found = sniff(head)
    name = filename or ""
    if found is not None:
        mime, ext = found
        if mime in VIDEO_TYPES and (docs._ext(name) in docs.AUDIO_EXT or (content_type or "").startswith("audio/")):
            fmt, aext = docs.audio_format(content_type, name)
            return "audio", "audio/mp4" if fmt == "m4a" else (content_type or mime), aext
        return ("video" if mime in VIDEO_TYPES else "image"), mime, ext
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype in ("application/octet-stream", "binary/octet-stream"):
        ctype = ""
    what = docs.classify(head, ctype, name)
    if what == "old_office":
        raise HTTPException(status_code=415, detail=OLD_OFFICE)
    if what == "audio":
        import filetype

        guessed = filetype.guess(head)
        fmt, ext = docs.audio_format(guessed.mime if guessed else ctype, name)
        return "audio", (guessed.mime if guessed else ctype) or "audio/mpeg", ext
    if what == "document":
        fmt = docs.document_format(head, ctype, name) if not head.startswith(b"PK") else None
        if head.startswith(b"PK"):
            ext = docs._ext(name) if docs._ext(name) in docs.DOC_EXT else ".zip"
        else:
            ext = docs.FORMATS[fmt][2] if fmt else (docs._ext(name) or ".txt")
        return "document", ctype or (docs.FORMATS[fmt][1] if fmt else "application/octet-stream"), ext
    return None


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


def _document_ok(path, filename: str | None, mime: str | None) -> str | None:
    """The document's format if it really is one we read (zip-based files are checked inside), else None."""
    from app.pipeline import documents as docs

    with open(path, "rb") as f:
        head = f.read(1024 * 1024)
    data = path.read_bytes() if head.startswith(b"PK") else head
    return docs.document_format(data, mime, filename)


def _pdf_opens(path) -> bool:
    from pypdf import PdfReader

    try:
        reader = PdfReader(path)
        return reader.is_encrypted or len(reader.pages) > 0
    except Exception:  # noqa: BLE001 — truncated/corrupt
        return False


_UPLOAD_PREFIX = {"image": "img:", "video": "vid:", "document": "doc:", "audio": "aud:"}


@router.post("/upload", status_code=201)
async def upload(response: Response, file: UploadFile = File(...), note: str | None = Form(None),
                 vaults: list[str] | None = Form(None), user: User = Depends(current_user),
                 session: Session = Depends(get_session)):
    """A screenshot/image, a screen recording, a document (PDF, Word, PowerPoint, Excel, EPUB, OpenDocument, RTF,
    text, Markdown, CSV, JSON) or an audio file (podcast, talk, voice memo). The type comes from the bytes (see
    `sniff_upload`); anything else is refused with 415 before an item is made, anything too big with 413. `vaults`:
    repeat the form field (ids or names), or one comma-separated value; default the personal vault."""
    import json

    refs = [v.strip() for x in (vaults or []) for v in str(x).split(",") if v.strip()]
    vault_ids = resolve_vault_refs(session, user.id, refs)
    settings = get_settings()
    storage = Storage(settings.data_dir)
    first = await file.read(1024 * 1024)
    found = sniff_upload(first, file.filename, file.content_type) if first else None
    if found is None:
        raise HTTPException(status_code=415, detail=NOT_MEDIA)
    kind, mime, ext = found
    _check_source_enabled(kind)
    fetch_opts = settings.pipeline.step("fetch")
    limit = {"image": MAX_IMAGE, "video": MAX_VIDEO, "audio": MAX_VIDEO,
             "document": int(getattr(fetch_opts, "max_document_mb", 50)) * 1024 * 1024}[kind]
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
        if kind == "image" and not _image_opens(tmp):
            raise HTTPException(status_code=415, detail="That image is damaged or incomplete, so it can't be read. "
                                                        "Try saving the screenshot again.")
        if kind == "document":
            from app.pipeline import documents as docs

            fmt = _document_ok(tmp, file.filename, mime)
            if fmt is None:
                raise HTTPException(status_code=415, detail=NOT_MEDIA)
            if fmt == "pdf" and not _pdf_opens(tmp):
                raise HTTPException(status_code=415, detail="That PDF is damaged or incomplete, so it can't be read. "
                                                            "Try downloading it again.")
            ext = docs.FORMATS[fmt][2]
        key = _UPLOAD_PREFIX[kind] + digest.hexdigest()
        note = (note or "").strip() or None
        if existing := _existing(session, key):
            return _duplicate(session, existing, note, response, user, vault_ids)
        link = None
        if note:
            try:
                link = parse_source(note).url
            except UnsupportedUrl:
                pass
        reel = Reel(kind=kind, source_key=key, url=link, status="queued", current_step="fetch",
                    source_title=(file.filename or None))
        session.add(reel)
        add_to_vaults(session, reel, vault_ids, user.id)  # flushes: the id names the files' folder
        folder = storage.reel_dir(reel.id)
        dest = folder / f"upload{ext}"
        shutil.move(tmp, dest)
        if kind in ("video", "audio"):
            reel.video_path = storage.relative(dest)
        elif kind == "image":
            reel.images = [storage.relative(dest)]
        if kind in ("document", "audio"):  # the original name and type, for re-reading it later (StoredFileFetcher)
            (folder / "upload.json").write_text(json.dumps({"filename": file.filename, "mime": mime}))
        return _created(session, reel, user, vault_ids, note)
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
               scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    """The library, newest first. `scope`: all (every vault I'm in) | personal | vault:<id>."""
    sc = resolve_scope(session, user, scope)
    q = select(Reel).where(visible(sc))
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
    if collection_id is not None:  # collections are personal: someone else's is an empty list, not a peek into it
        q = q.where(Reel.collection_links.any((ReelCollection.collection_id == collection_id)
                                              & ReelCollection.source.in_(("user", "auto"))
                                              & ReelCollection.collection.has(Collection.user_id == user.id)))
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
    rows = session.scalars(q.options(*card_options()).order_by(Reel.created_at.desc(), Reel.id.desc()).limit(limit + 1)
                           .offset(0 if cursor else max(0, offset))).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [reel_card(r, user.id) for r in rows], "total": total,
            "next_cursor": _encode_cursor(rows[-1]) if more and rows else None}


@router.get("/{reel_id}/related")
def related(reel_id: int, limit: int = 5, scope: str = "all", user: User = Depends(current_user),
            session: Session = Depends(get_session)):
    """Other saves (that the user can see, in `scope`) connected to this one, strongest first: explained connections
    (either direction, with their kind), saves that mention the same Deeper nodes, then nearest by meaning."""
    from app.connect import link_kind
    from app.models import Node, ReelNode

    sc = resolve_scope(session, user, scope)
    get_visible_reel(session, resolve_scope(session, user), reel_id)
    limit = max(1, min(limit, 20))
    found: dict[int, dict] = {}
    for link in session.scalars(select(ReelLink).where((ReelLink.reel_id == reel_id) | (ReelLink.other_id == reel_id))
                                .order_by(ReelLink.score.desc().nulls_last())):
        other = link.other_id if link.reel_id == reel_id else link.reel_id
        found.setdefault(other, {"link_reason": link.reason, "link_kind": link_kind(link)})
    shared = session.execute(select(ReelNode.reel_id, Node.name).join(Node, Node.id == ReelNode.node_id)
                             .where(ReelNode.node_id.in_(select(ReelNode.node_id).where(ReelNode.reel_id == reel_id)),
                                    ReelNode.reel_id != reel_id, Node.status == "ready")).all()
    by_other: dict[int, list[str]] = {}
    for other, name in shared:
        by_other.setdefault(other, []).append(name)
    for other, names in sorted(by_other.items(), key=lambda x: -len(x[1])):
        entry = found.setdefault(other, {"link_reason": None, "link_kind": "same_subject"})
        entry["shared_nodes"] = names[:3]
        if not entry["link_reason"]:
            entry["link_reason"] = "Both mention " + ", ".join(names[:2])
    rows = session.execute(text("""
        WITH me AS (SELECT embedding FROM chunks WHERE reel_id = :id AND kind = 'summary' LIMIT 1)
        SELECT c.reel_id, min(c.embedding <=> (SELECT embedding FROM me)) AS d
        FROM chunks c JOIN reels r ON r.id = c.reel_id AND r.status = 'ready'
        WHERE c.reel_id <> :id AND c.kind IN ('summary', 'insight') AND (SELECT embedding FROM me) IS NOT NULL
          AND """ + visible_sql("r") + """
        GROUP BY c.reel_id ORDER BY d LIMIT :lim"""),
        {"id": reel_id, "lim": limit, **visible_params(sc)}).all()
    for r in rows:
        if r.d <= get_settings().related_max_distance:
            found.setdefault(r.reel_id, {"link_reason": None, "link_kind": None})
    ids = list(found)
    reels = {r.id: r for r in session.scalars(select(Reel).options(*card_options()).where(Reel.id.in_(ids), Reel.status == "ready", visible(sc)))}
    items = [reel_card(reels[i], user.id) | found[i] for i in ids if i in reels]
    return {"items": items[:max(limit, sum(1 for x in items if x["link_reason"]))][:20]}


@router.post("/reprocess-all")
def reprocess(from_step: str = "understand", owner: User = Depends(require_owner),
              session: Session = Depends(get_session)):
    """Re-run the pipeline over the whole server (instance owner only)."""
    try:
        return {"queued": reprocess_all(session, from_step)}
    except ValueError:
        raise HTTPException(status_code=422, detail="Unknown step")


@router.post("/retry-failed")
def retry_failed(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Try the user's failed saves again, behind anything shared meanwhile. Skips the ones that would only fail again
    (deleted posts, Reddit without its key)."""
    editable = select(VaultItem.reel_id).join(VaultMember, VaultMember.vault_id == VaultItem.vault_id).where(
        VaultMember.user_id == user.id, VaultMember.role.in_(("editor", "owner")))
    failed = session.scalars(select(Reel).where(Reel.status == "failed", Reel.id.in_(editable)).order_by(Reel.id)).all()
    again = [r.id for r in failed if can_retry(r, get_settings())]
    for reel_id in again:
        retry_reel(session, reel_id, priority=jobs.IMPORT_PRIORITY)
    return {"queued": len(again), "skipped": len(failed) - len(again)}


def _detail(session: Session, reel: Reel, user: User) -> dict:
    # creator_id lets the item page link @handle to the creator page.
    return reel_detail(session, reel, user.id) | {"creator_id": reel.creator_id}


def _get(session: Session, user: User, reel_id: int) -> Reel:
    return get_visible_reel(session, resolve_scope(session, user), reel_id)


@router.get("/{reel_id}")
def get_reel(reel_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return _detail(session, _get(session, user, reel_id), user)


class ReelPatch(BaseModel):
    note: str | None = None
    tags: list[str] | None = None
    topic_ids: list[int] | None = None


@router.patch("/{reel_id}")
def patch_reel(reel_id: int, body: ReelPatch, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """`note` is the user's private note (anyone who can see the item); `tags` / `topic_ids` change the shared item
    (an editor of a vault holding it)."""
    reel = _get(session, user, reel_id)
    if body.topic_ids is not None or body.tags is not None:
        writable_reel(session, user.id, reel_id)
    if body.topic_ids is not None:
        old_topics = sorted(t.name for t in reel.topics)  # learning: record from→to
        reel.topics = list(session.scalars(select(Topic).where(Topic.id.in_(body.topic_ids))))
        record(session, "topics_changed", user_id=user.id, reel_id=reel.id,
               **{"from": old_topics, "to": sorted(t.name for t in reel.topics)})
        reel.topics_locked = True  # the owner chose these; reprocessing keeps them
    if body.tags is not None:
        reel.tags = [t.strip() for t in body.tags if t.strip()]
    if body.note is not None and set_note(session, reel, user.id, body.note.strip() or None):
        if body.note.strip():  # learning signal
            record(session, "note_added", user_id=user.id, reel_id=reel.id, text=body.note.strip())
        if reel.status == "ready":
            retry_reel(session, reel.id, from_step="index")
    session.commit()
    return _detail(session, reel, user)


@router.post("/{reel_id}/retry")
def retry(reel_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    writable_reel(session, user.id, reel_id)
    reel = retry_reel(session, reel_id)
    return reel_card(reel, user.id)


@router.delete("/{reel_id}", status_code=204)
def delete_reel(reel_id: int, vault_id: int | None = None, user: User = Depends(current_user),
                session: Session = Depends(get_session)):
    """Remove the item from `vault_id`, or (without it) from every vault the user can edit that holds it. It is
    deleted, with its files, only when no vault holds it any more. Topic syntheses and weekly digests of those vaults
    that cited it are re-written (queued) or, with nothing left to write about, cleared."""
    reel = _get(session, user, reel_id)
    roles = memberships(session, user.id)
    held = [vi.vault_id for vi in reel.vault_items if vi.vault_id in roles]
    targets = [v for v in held if (vault_id is None or v == vault_id) and at_least(roles[v], "editor")]
    if not targets:
        if vault_id is not None and vault_id not in held:
            raise HTTPException(status_code=404, detail="Item not found in this vault")
        raise HTTPException(status_code=403, detail="You can only view this item")
    deleted = remove_from_vaults(session, reel, targets)
    session.commit()
    if deleted:
        discard_files(reel_id)
    return Response(status_code=204)
