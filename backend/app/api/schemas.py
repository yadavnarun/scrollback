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
    return "portrait" if r.kind == "instagram" else "landscape"


def collection_refs(r):
    from app.api.collections import collection_refs as refs

    return refs(r)


def _steps(kind: str | None) -> list[str]:
    """The pipeline steps a save of this kind goes through with the current config (for progress dots)."""
    from app.pipeline.steps import item_steps

    return item_steps(kind or "instagram")


def reel_card(r: Reel) -> dict:
    return {
        "id": r.id, "kind": r.kind, "source_key": r.source_key, "url": r.url, "source_title": r.source_title, "status": r.status, "error": r.error,
        "current_step": r.current_step, "steps": _steps(r.kind), "error_code": r.error_code, "title": r.title, "summary": r.summary,
        "thumb_aspect": _aspect(r), "partial": bool((r.features or {}).get("partial")),
        "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None,
        "creator_handle": r.creator.handle if r.creator else None,
        "topics": [{"id": t.id, "name": t.name} for t in sorted(r.topics, key=lambda t: t.name)],
        "note": r.note, "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def reel_detail(session: Session, r: Reel) -> dict:
    snap = session.scalar(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == r.id)
                          .order_by(MetricsSnapshot.captured_at.desc()).limit(1))
    return reel_card(r) | {
        "insights": [{"id": i.id, "text": i.text, "importance": i.importance,
                      "in_recall": bool(i.card and not i.card.suspended), "feedback": i.feedback, "kind": i.kind, "try_it": i.try_it,
                      "practicing": any(p.status == "planned" for p in i.practices), "at_s": i.at_s} for i in r.insights],
        "transcript_segments": r.transcript_segments or [],
        "collections": collection_refs(r),
        "tags": r.tags or [], "caption": r.caption, "error_code": r.error_code, "error_detail": r.error_detail,
        "transcript_original": r.transcript_original, "transcript_lang": r.transcript_lang,
        "transcript_en": r.transcript_en, "screen_text": r.screen_text, "body_text": r.body_text,
        "image_urls": [f"/media/{r.id}/image/{i}" for i in range(len(r.images or []))],
        "video_url": f"/media/{r.id}/video" if r.video_path else None,
        "features": r.features or {}, "duration_s": r.duration_s,
        "posted_at": r.posted_at.isoformat() if r.posted_at else None,
        "metrics": {"views": snap.views, "likes": snap.likes, "comments": snap.comments,
                    "captured_at": snap.captured_at.isoformat()} if snap else None,
    }
