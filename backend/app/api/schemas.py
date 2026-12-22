from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MetricsSnapshot, Reel


def _aspect(r: Reel) -> str:
    """'portrait' for reels/shorts, 'landscape' for everything else with an image."""
    if (r.features or {}).get("thumb_aspect") in ("portrait", "landscape"):
        return r.features["thumb_aspect"]
    meta = r.raw_meta or {}
    w, h = meta.get("width"), meta.get("height")
    if w and h:
        return "portrait" if h > w else "landscape"
    return "portrait" if r.kind in ("instagram", "tiktok") else "landscape"


def collection_refs(r, user_id: int | None = None):
    from app.api.collections import collection_refs as refs

    return refs(r, user_id)


def _steps(kind: str | None) -> list[str]:
    """The pipeline steps a save of this kind goes through with the current config (for progress dots)."""
    from app.pipeline.steps import item_steps

    return item_steps(kind or "instagram")


def file_type(r: Reel) -> str | None:
    """Short label of a document's or audio file's type ("PDF", "DOCX", "MP3") for badges; None otherwise."""
    feats = r.features or {}
    if r.kind == "document":
        return (feats.get("document") or {}).get("label") or "DOC"
    if r.kind == "audio":
        return (feats.get("audio") or {}).get("label") or "AUDIO"
    return None


def document_info(r: Reel) -> dict | None:
    doc = (r.features or {}).get("document")
    if r.kind != "document" or not doc:
        return None
    keys = ("format", "label", "mime", "pages", "page_unit", "words", "author", "doc_title", "published", "size_bytes",
            "filename", "origin", "scanned", "arxiv_id")
    return {k: doc.get(k) for k in keys} | {"url": f"/media/{r.id}/document" if doc.get("path") else None}


def card_options() -> tuple:
    """Load options for a list of `reel_card`s: what every card shows comes along in a few queries instead of three per
    item, and the long texts no card shows stay in the database."""
    from sqlalchemy.orm import defer, joinedload, selectinload

    return (joinedload(Reel.creator), selectinload(Reel.topics), selectinload(Reel.user_notes),
            *(defer(c) for c in (Reel.transcript_original, Reel.transcript_en, Reel.transcript_segments,
                                 Reel.screen_text, Reel.body_text)))


def reel_card(r: Reel, user_id: int | None = None) -> dict:
    """The list/card shape of an item, as `user_id` sees it (`note` is their own note)."""
    return {
        "id": r.id, "kind": r.kind, "source_key": r.source_key, "url": r.url, "source_title": r.source_title, "status": r.status, "error": r.error,
        "current_step": r.current_step, "steps": _steps(r.kind), "error_code": r.error_code, "title": r.title, "summary": r.summary,
        "thumb_aspect": _aspect(r), "partial": bool((r.features or {}).get("partial")),
        "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None, "file_type": file_type(r),
        "creator_handle": r.creator.handle if r.creator else None,
        "topics": [{"id": t.id, "name": t.name} for t in sorted(r.topics, key=lambda t: t.name)],
        "note": r.note_of(user_id), "created_at": r.created_at.isoformat() if r.created_at else None,
        "sample": (r.source_key or "").startswith("sample:"),  # from the sample library (app.sample)
    }


def _in_recall(i, user_id) -> bool:
    c = i.card_of(user_id)
    return bool(c and not c.suspended)


def _deeper(session: Session, r: Reel) -> dict:
    from app.api.research import deeper_for

    return deeper_for(session, r)


def reel_detail(session: Session, r: Reel, user_id: int | None = None) -> dict:
    """The item page, as `user_id` sees it: their note, Recall stars, practices and collections; the vaults (of
    theirs) that hold it, with each vault's note; and their role (`can_edit`: editor/owner of one of those vaults)."""
    from app.vaults import at_least, best_role, vault_refs

    snap = session.scalar(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == r.id)
                          .order_by(MetricsSnapshot.captured_at.desc()).limit(1))
    vaults = vault_refs(session, r, user_id) if user_id else []
    return reel_card(r, user_id) | {
        "insights": [{"id": i.id, "text": i.text, "importance": i.importance,
                      "in_recall": _in_recall(i, user_id), "feedback": i.feedback, "kind": i.kind, "try_it": i.try_it,
                      "practicing": any(p.status == "planned" for p in i.practices_of(user_id)), "at_s": i.at_s}
                     for i in r.insights],
        "transcript_segments": r.transcript_segments or [],
        "collections": collection_refs(r, user_id),
        "vaults": vaults, "can_edit": at_least(best_role(v["role"] for v in vaults), "editor"),
        "tags": r.tags or [], "caption": r.caption, "error_code": r.error_code, "error_detail": r.error_detail,
        "transcript_original": r.transcript_original, "transcript_lang": r.transcript_lang,
        "transcript_en": r.transcript_en, "screen_text": r.screen_text, "body_text": r.body_text,
        "image_urls": [f"/media/{r.id}/image/{i}" for i in range(len(r.images or []))],
        "video_url": f"/media/{r.id}/video" if r.video_path and r.kind != "audio" else None,
        "audio_url": f"/media/{r.id}/video" if r.video_path and r.kind == "audio" else None,
        "document": document_info(r),
        "outline": [{"where": p.get("where"), "summary": p.get("summary")}
                    for p in ((r.features or {}).get("long_doc") or {}).get("parts") or []] or None,
        "features": r.features or {}, "duration_s": r.duration_s,
        "deeper": _deeper(session, r),
        "posted_at": r.posted_at.isoformat() if r.posted_at else None,
        "metrics": {"views": snap.views, "likes": snap.likes, "comments": snap.comments,
                    "captured_at": snap.captured_at.isoformat()} if snap else None,
    }
