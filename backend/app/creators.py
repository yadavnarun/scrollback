"""Following creators: check for new posts, track metrics over time, and analyse what works."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.models import Creator, MetricsSnapshot, Reel

log = logging.getLogger("reel.creators")
POLL_EVERY = timedelta(hours=6)
SEEN_KEEP = 200


class NotSupported(Exception):
    pass


class Lister(Protocol):
    def list_recent(self, creator: Creator) -> list[dict]: ...


class YouTubeLister:
    """Recent videos and Shorts from a channel (no login needed)."""

    def list_recent(self, creator: Creator) -> list[dict]:
        import yt_dlp

        base = creator.profile_url or f"https://www.youtube.com/@{creator.handle}"
        out, seen, failures = [], set(), 0
        for tab in ("videos", "shorts"):
            try:
                with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": 10}) as y:
                    info = y.extract_info(f"{base.rstrip('/')}/{tab}", download=False)
            except Exception as e:  # noqa: BLE001 — a channel may have no Shorts tab
                log.info("list %s/%s failed: %s", base, tab, e)
                failures += 1
                continue
            for e in info.get("entries") or []:
                if e and e.get("id") and e["id"] not in seen:
                    seen.add(e["id"])
                    out.append({"id": e["id"], "url": f"https://www.youtube.com/watch?v={e['id']}", "title": e.get("title"),
                                "view_count": e.get("view_count"), "like_count": None, "comment_count": None})
        if failures == 2:
            raise RuntimeError("couldn't list the channel (network or YouTube change)")
        return out


class InstagramLister:
    def list_recent(self, creator: Creator) -> list[dict]:
        raise NotSupported("Instagram doesn't allow automatic checks for new reels. Share their new reels as you see them — "
                           "likes and comments of reels you've saved are refreshed daily.")


LISTERS: dict[str, Lister] = {"youtube": YouTubeLister(), "instagram": InstagramLister()}
KEY_PREFIX = {"youtube": "yt:", "instagram": "ig:"}


def poll_creator(session: Session, creator: Creator, lister: Lister, notifier=None) -> list[Reel]:
    """First poll only records what already exists (no backfill); later polls save new posts."""
    now = datetime.now(timezone.utc)
    creator.last_polled_at = now
    try:
        entries = lister.list_recent(creator)
    except NotSupported as e:
        creator.poll_error = str(e)
        session.flush()
        return []
    except Exception as e:  # noqa: BLE001
        creator.poll_error = f"Couldn't check for new posts: {e}"[:300]
        session.flush()
        return []
    creator.poll_error = None
    prefix = KEY_PREFIX.get(creator.platform, f"{creator.platform}:")
    baseline = creator.seen_ids is None
    if baseline and not entries:
        session.flush()  # nothing listed yet — keep waiting for a real baseline
        return []
    seen = list(creator.seen_ids or [])
    created: list[Reel] = []
    for e in entries:
        key = prefix + e["id"]
        reel = session.scalar(select(Reel).where(Reel.source_key == key))
        if reel is not None and any(e.get(k) is not None for k in ("view_count", "like_count", "comment_count")):
            prev = _latest_views(session, reel.id)
            new = {"views": e.get("view_count"), "likes": e.get("like_count"), "comments": e.get("comment_count")}
            if any(v is not None and v != prev[k] for k, v in new.items()):  # only record changes
                session.add(MetricsSnapshot(reel_id=reel.id, views=new["views"], likes=new["likes"],
                                            comments=new["comments"], raw={"source": "creator_poll"}))
                session.flush()
        if e["id"] in seen:
            continue
        seen.insert(0, e["id"])
        if baseline or reel is not None:
            continue
        reel = Reel(kind=creator.platform, source_key=key, url=e["url"], source="creator_poll", creator_id=creator.id,
                    source_title=e.get("title"), status="queued", current_step="fetch")
        session.add(reel)
        _file_for_follower(session, reel, creator)
        jobs.enqueue(session, reel.id)
        created.append(reel)
    creator.seen_ids = seen[:SEEN_KEEP]
    session.flush()
    if created and notifier is not None:
        from app.notify import safe_notify

        safe_notify(notifier, session, f"New from @{creator.handle}",
                    created[0].source_title or "New post saved", "/creators/" + str(creator.id),
                    user_ids=[_follower(session, creator)])
    return created


def _follower(session: Session, creator: Creator) -> int:
    """Whose library a followed creator's new posts go to: whoever followed them (else the instance owner)."""
    from app.vaults import instance_owner_id

    return creator.followed_by_id or instance_owner_id(session)


def _file_for_follower(session: Session, reel: Reel, creator: Creator) -> None:
    from app.vaults import add_to_vaults, personal_vault_id

    uid = _follower(session, creator)
    add_to_vaults(session, reel, [personal_vault_id(session, uid)], uid)


def poll_due_creators(session: Session, notifier=None, listers: dict | None = None) -> int:
    listers = listers or LISTERS
    cutoff = datetime.now(timezone.utc) - POLL_EVERY
    due = session.scalars(select(Creator).where(Creator.followed.is_(True),
                                                (Creator.last_polled_at.is_(None)) | (Creator.last_polled_at < cutoff))).all()
    n = 0
    for c in due:
        if c.platform in listers:
            n += len(poll_creator(session, c, listers[c.platform], notifier))
    session.commit()
    return n


def refresh_instagram_metrics(session: Session, limit: int = 20) -> int:
    """Likes/comments for recent Instagram saves from followed creators, via the public link preview."""
    import httpx

    from app.pipeline.fetchers import CRAWLER_UA, _IG_DESC, parse_compact

    since = datetime.now(timezone.utc) - timedelta(days=60)
    today = datetime.now(timezone.utc) - timedelta(hours=20)
    reels = session.scalars(select(Reel).join(Creator, Creator.id == Reel.creator_id).where(
        Creator.followed.is_(True), Reel.kind == "instagram", Reel.status == "ready", Reel.created_at > since,
        ~Reel.id.in_(select(MetricsSnapshot.reel_id).where(MetricsSnapshot.captured_at > today))).limit(limit)).all()
    n = 0
    with httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": CRAWLER_UA}) as http:
        for r in reels:
            try:
                html = http.get(r.url).text
            except httpx.HTTPError:
                continue
            import re

            m = re.search(r'og:description"\s+content="([^"]*)"', html)
            d = _IG_DESC.match(__import__("html").unescape(m.group(1))) if m else None
            if d:
                session.add(MetricsSnapshot(reel_id=r.id, likes=parse_compact(d.group(1)), comments=parse_compact(d.group(2)),
                                            raw={"source": "preview"}))
                n += 1
    session.commit()
    return n


def _latest_views(session: Session, reel_id: int) -> dict:
    """Latest known value per metric (snapshots from different sources fill different fields)."""
    out = {"views": None, "likes": None, "comments": None}
    snaps = session.scalars(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == reel_id)
                            .order_by(MetricsSnapshot.captured_at.desc(), MetricsSnapshot.id.desc())).all()
    for s in snaps:
        for k in out:
            if out[k] is None and getattr(s, k) is not None:
                out[k] = getattr(s, k)
    return out


def creator_items(session: Session, creator_id: int, scope=None) -> list[dict]:
    """The creator's ready saves (only those visible in `scope`, when given)."""
    q = select(Reel).where(Reel.creator_id == creator_id, Reel.status == "ready")
    if scope is not None:
        from app.vaults import visible

        q = q.where(visible(scope))
    rows = session.scalars(q.order_by(Reel.created_at.desc(), Reel.id.desc()).limit(60)).all()
    out = []
    for r in rows:
        f = r.features or {}
        out.append({"id": r.id, "title": r.title or r.source_title, "hook": f.get("hook"), "format": f.get("format"),
                    "duration_s": r.duration_s, "posted_at": r.posted_at.isoformat() if r.posted_at else None,
                    "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None, "kind": r.kind,
                    **_latest_views(session, r.id)})
    return out


class Analyst(Protocol):
    def analyse(self, handle: str, items: list[dict]) -> str: ...


class LLMCreatorAnalyst:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["markdown"],
              "properties": {"markdown": {"type": "string"}}}

    def analyse(self, handle: str, items: list[dict]) -> str:
        from app.ai import structured

        from app.prompts import render

        prompt = render("creator", handle=handle, items=items)
        data = structured(prompt, self.SCHEMA, task="ask", system=render("creator_system"), timeout=240)
        return data["markdown"].strip()


def analyse_creator(session: Session, creator_id: int, analyst: Analyst) -> None:
    c = session.get(Creator, creator_id)
    items = creator_items(session, creator_id) if c else []
    if not c or not items:
        log.warning("creator analysis %s skipped: %s", creator_id, "no such creator" if not c else "no saved posts")
        return
    c.analysis = analyst.analyse(c.handle, items)
    c.analysis_citations = [{"n": n, "reel_id": i["id"], "title": i["title"] or "Untitled", "creator_handle": c.handle,
                             "thumb_url": i["thumb_url"], "kind": i["kind"]} for n, i in enumerate(items, 1)]
    c.analysis_at = datetime.now(timezone.utc)
    session.flush()
