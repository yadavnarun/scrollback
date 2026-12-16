"""Bulk import: from 1 save to hundreds on day one (docs/importing.md).

Flow:
1. `preview` — the links found in a paste or an export file (app.import_parsers), YouTube playlists expanded, each
   one run through the same `parse_source` a single share uses (so the same dedupe key), then sorted into new /
   already in your library / already on this server. Stored as a 'draft' Import.
2. `start` — the user picks which kinds, which vaults (same rule as a share: editor or owner) and full or quick.
   New links become ordinary saves (source "import", import_id set) queued at IMPORT_PRIORITY, so anything shared
   meanwhile still goes first. Links already on the server are put into the chosen vaults, as sharing them again
   would; nothing is processed twice.
3. Progress, pause (waiting jobs pushed far into the future), resume, cancel (waiting items that never started are
   taken out of the import's vaults, which deletes them when nothing else holds them).

Quick import (mode "quick"): each item is fetched and indexed only — title, text, captions/subtitles, embeddings; no
AI calls — by the `quick_import` job (`quick_process`, below), so search works within minutes. "Understand these"
(`queue_understanding`) later sends them through the normal pipeline from the first step quick import didn't run.
This drives the step registry's public API (configured_steps, StepContext) and leaves app.pipeline.steps alone.

Imported items never send a push notification each (app.tasks drops the notifier for them): 2,000 "Filed under…"
pings would be a punishment, and the imports page shows progress and failures instead.
"""
from __future__ import annotations

import copy
import dataclasses
import ipaddress
import logging
import re
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import jobs
from app.import_parsers import Found, ImportFormatError, playlist_id
from app.instagram import UnsupportedUrl
from app.models import Import, Reel, User
from app.sources import parse_source

log = logging.getLogger("reel.import")

MAX_PER_IMPORT = 2000           # new saves queued by one import
MAX_PLAYLISTS = 5               # YouTube playlists expanded per import
MAX_UPLOAD = 20 * 1024 * 1024   # an export file (zip included)
DRAFT_TTL = timedelta(days=1)
QUICK_STEPS = ("fetch", "media", "index")  # quick import: download, thumbnail/audio, search index — no AI
PRIVATE_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home", ".arpa")
VIDEO_KINDS = ("instagram", "youtube", "tiktok", "x", "video")
SOURCE_LABEL = {"text": "Pasted links", "bookmarks": "Browser bookmarks", "pocket": "Pocket export",
                "raindrop": "Raindrop export", "readwise": "Readwise Reader export", "csv": "CSV file",
                "instagram": "Instagram saved posts", "takeout": "YouTube (Google Takeout)",
                "youtube_playlist": "YouTube playlist", "html": "Web page / HTML file", "json": "JSON file"}
_JOB_TASKS = "('process_reel', 'quick_import')"


# ---------- sorting links ----------

def _private_host(host: str) -> bool:
    """A link to this machine or the local network, judged from the name alone (no DNS: an import can hold thousands
    of hosts). The SSRF guard (app.net) still checks every fetch; this only keeps intranet bookmarks out of the
    queue, where they would just fail."""
    from app.net import private_urls_allowed

    host = (host or "").strip("[]").lower().rstrip(".")
    if not host:
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        local = host == "localhost" or host.endswith(PRIVATE_SUFFIXES) or "." not in host
        return local and not private_urls_allowed()
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return not (addr.is_global and not addr.is_multicast) and not private_urls_allowed()


def sort_links(links: list[str], settings) -> tuple[list[dict], dict]:
    """Unique saveable links as entries {u: url, k: dedupe key, t: kind}, and what was skipped and why."""
    from urllib.parse import urlsplit

    skipped = {"unsupported": 0, "profiles": 0, "private": 0, "turned_off": 0, "repeats": 0}
    off: dict[str, int] = {}
    seen: set[str] = set()
    entries: list[dict] = []
    for url in links:
        try:
            host = urlsplit(url).hostname or ""
        except ValueError:
            skipped["unsupported"] += 1
            continue
        if _private_host(host):
            skipped["private"] += 1
            continue
        try:
            parsed = parse_source(url)
        except (UnsupportedUrl, ValueError):
            skipped["unsupported"] += 1
            continue
        if parsed.kind == "creator":  # a profile or channel: sharing one means "follow", not "save"
            skipped["profiles"] += 1
            continue
        if parsed.key in seen:
            skipped["repeats"] += 1
            continue
        seen.add(parsed.key)
        if not settings.source_enabled(parsed.kind):
            skipped["turned_off"] += 1
            off[parsed.kind] = off.get(parsed.kind, 0) + 1
            continue
        entries.append({"u": parsed.url, "k": parsed.key, "t": parsed.kind})
    if off:
        skipped["turned_off_kinds"] = off
    return entries, skipped


def _existing(session: Session, keys: list[str]) -> dict[str, int]:
    """source_key -> reel id for the keys already on this server (dedupe is global, as for single saves)."""
    out: dict[str, int] = {}
    for i in range(0, len(keys), 1000):
        chunk = keys[i:i + 1000]
        out.update(session.execute(select(Reel.source_key, Reel.id).where(Reel.source_key.in_(chunk))).all())
    return out


def _visible(session: Session, user: User, ids: list[int]) -> set[int]:
    from app.vaults import resolve_scope, visible_ids

    sc = resolve_scope(session, user)
    out: set[int] = set()
    for i in range(0, len(ids), 1000):
        out |= visible_ids(session, sc, ids[i:i + 1000])
    return out


# ---------- AI-call estimate ----------

def estimate(new_by_kind: dict[str, int], settings) -> dict:
    """Roughly how many AI calls processing these saves will make, so nobody is surprised by a bill: understand (1),
    verify (1, plus a re-write now and then), craft (videos, 1), connections (1), and Deeper research when it runs
    automatically (a plan + one note per thing researched). Long documents and topic pages add a few more."""
    from app.pipeline.registry import configured_steps

    research = settings.research
    per_research = (1 + research.max_nodes) if research.mode == "auto" and research.daily_limit > 0 else 0
    base_total = 0.0
    n = 0
    for kind, count in new_by_kind.items():
        steps = {s.name for s in configured_steps(kind, settings)}
        per = 1.0  # connections
        if "understand" in steps:
            per += 1
        if "verify" in steps and settings.pipeline.step("verify").mode != "off":
            per += 1.3 if settings.pipeline.step("verify").mode == "check+rewrite" else 1
        if "craft" in steps and kind in VIDEO_KINDS:
            per += 1
        base_total += per * count
        n += count
    researched = min(n, research.daily_limit * 30) if per_research else 0  # Deeper's daily cap, over a month
    full = round(base_total + researched * per_research)
    return {"saves": n, "full": full, "without_research": round(base_total), "quick": 0,
            "per_save": round(full / n, 1) if n else 0, "research_mode": research.mode,
            "research_daily_limit": research.daily_limit}


# ---------- YouTube playlists ----------

def youtube_cookies(storage_root: Path) -> Path | None:
    """The uploaded cookies.txt, when it also holds youtube.com cookies (needed for Watch Later and private lists)."""
    p = Path(storage_root) / "instagram_cookies.txt"
    try:
        return p if p.exists() and "youtube.com" in p.read_text(errors="ignore") else None
    except OSError:
        return None


def expand_playlist(url: str, limit: int, cookies: Path | None = None) -> list[str]:
    """Video links of a YouTube playlist (yt-dlp flat extraction: one listing, no downloads), as app.creators lists a
    channel. A private list (Watch Later, Liked) needs YouTube cookies; the cookie file is copied first, since
    yt-dlp writes cookies back when it's done."""
    import yt_dlp

    lid = playlist_id(url) or ""
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True,
            "playlistend": max(1, limit), "socket_timeout": 20}
    with tempfile.TemporaryDirectory() as d:
        if cookies is not None:
            copy_path = Path(d) / "cookies.txt"
            shutil.copyfile(cookies, copy_path)
            opts["cookiefile"] = str(copy_path)
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(f"https://www.youtube.com/playlist?list={lid}", download=False)
        except Exception as e:  # noqa: BLE001 — yt-dlp's DownloadError and friends
            if lid in ("WL", "LL") and cookies is None:
                raise ImportFormatError(
                    "Watch Later and Liked videos are private: YouTube shows them only to a signed-in account. Add a "
                    "cookies.txt that includes youtube.com cookies in Settings, or export the list with Google Takeout "
                    "and upload its CSV (see docs/importing.md).") from None
            log.info("playlist %s failed: %s", lid, e)
            raise ImportFormatError("Couldn't open that YouTube playlist. It may be private or deleted — or YouTube "
                                    "didn't answer; try again in a minute.") from None
    out = []
    for e in (info or {}).get("entries") or []:
        vid = (e or {}).get("id")
        if isinstance(vid, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            out.append(f"https://www.youtube.com/watch?v={vid}")
    if not out and lid in ("WL", "LL") and cookies is None:
        raise ImportFormatError("Watch Later is private: add YouTube cookies in Settings, or upload the Google Takeout "
                                "CSV instead (see docs/importing.md).")
    return out


def expand_playlists(found: Found, storage_root: Path, expander=None) -> Found:
    """Replace playlist links with their videos (at most MAX_PLAYLISTS lists, MAX_PER_IMPORT videos each)."""
    expander = expander or expand_playlist
    lists = [u for u in found.links if playlist_id(u)]
    if not lists:
        return found
    if len(lists) > MAX_PLAYLISTS:
        raise ImportFormatError(f"That's {len(lists)} YouTube playlists — import at most {MAX_PLAYLISTS} at a time.")
    out = Found(source="youtube_playlist" if len(lists) == len(found.links) else found.source)
    cookies = youtube_cookies(storage_root)
    for u in found.links:
        if playlist_id(u):
            for v in expander(u, MAX_PER_IMPORT, cookies):
                out.add(v)
        else:
            out.add(u)
    return out


# ---------- preview / start ----------

def _forget_old_drafts(session: Session, user_id: int) -> None:
    session.execute(Import.__table__.delete().where(
        Import.user_id == user_id, Import.status == "draft",
        Import.created_at < datetime.now(timezone.utc) - DRAFT_TTL))


def preview(session: Session, user: User, found: Found, filename: str | None, settings) -> Import:
    """A draft import of these links (not yet queued)."""
    if not found.links:
        raise ImportFormatError("No links found in that. Paste text with links in it, or upload an export file "
                                "(see docs/importing.md for what each app gives you).")
    entries, skipped = sort_links(found.links, settings)
    _forget_old_drafts(session, user.id)
    imp = Import(user_id=user.id, status="draft", source=found.source[:40], filename=(filename or None) and filename[:300],
                 entries=entries, stats={"found": len(found.links), "skipped": skipped, "truncated": found.truncated})
    session.add(imp)
    session.flush()
    return imp


def classify(session: Session, user: User, entries: list[dict]) -> dict[str, dict]:
    """For each entry key: {"state": new | have (already in your library) | server (saved by someone else here)}."""
    existing = _existing(session, [e["k"] for e in entries])
    mine = _visible(session, user, list(existing.values()))
    out = {}
    for e in entries:
        rid = existing.get(e["k"])
        out[e["k"]] = {"state": "new" if rid is None else ("have" if rid in mine else "server"), "id": rid}
    return out


def describe(session: Session, user: User, imp: Import, settings) -> dict:
    """What the preview screen shows: totals by kind and state, what was skipped, the AI-call estimate."""
    states = classify(session, user, imp.entries)
    by_kind: dict[str, dict] = {}
    for e in imp.entries:
        row = by_kind.setdefault(e["t"], {"new": 0, "have": 0, "server": 0, "examples": []})
        st = states[e["k"]]["state"]
        row[st] += 1
        if st == "new" and len(row["examples"]) < 3:
            row["examples"].append(e["u"])
    new = sum(r["new"] for r in by_kind.values())
    new_by_kind = {k: r["new"] for k, r in by_kind.items()}
    capped = _cap(new_by_kind)
    return {"id": imp.id, "status": imp.status, "source": imp.source, "source_label": SOURCE_LABEL.get(imp.source, imp.source),
            "filename": imp.filename, "links": len(imp.entries), "new": new,
            "have": sum(r["have"] for r in by_kind.values()), "server": sum(r["server"] for r in by_kind.values()),
            "by_kind": by_kind, "skipped": (imp.stats or {}).get("skipped", {}),
            "found": (imp.stats or {}).get("found", len(imp.entries)), "truncated": (imp.stats or {}).get("truncated", False),
            "cap": MAX_PER_IMPORT, "over_cap": max(0, new - MAX_PER_IMPORT),
            "estimate": estimate(capped, settings)}


def _cap(new_by_kind: dict[str, int]) -> dict[str, int]:
    """The per-kind counts after MAX_PER_IMPORT (taken in kind order, as `start` queues them)."""
    out, left = {}, MAX_PER_IMPORT
    for k, n in new_by_kind.items():
        out[k] = min(n, left)
        left -= out[k]
    return out


def start(session: Session, user: User, imp: Import, kinds: list[str] | None, vault_refs: list | None, mode: str,
          settings) -> dict:
    """Queue the draft: new links become saves at import priority, links already here join the chosen vaults."""
    from app.review import seed_cards_for
    from app.synthesis import after_items_added
    from app.vaults import add_to_vaults, resolve_vault_refs

    if imp.status != "draft":
        raise HTTPException(status_code=409, detail="This import has already been started.")
    if mode not in ("full", "quick"):
        raise HTTPException(status_code=422, detail="mode must be full or quick")
    vault_ids = resolve_vault_refs(session, user.id, vault_refs)  # editor or owner, exactly as a single share
    wanted = set(kinds) if kinds is not None else None
    entries = [e for e in imp.entries if (wanted is None or e["t"] in wanted) and settings.source_enabled(e["t"])]
    states = classify(session, user, entries)
    queued = added = already = over = lost = 0
    quick = mode == "quick"
    for e in entries:
        st = states[e["k"]]
        if st["state"] != "new":
            reel = session.get(Reel, st["id"])
            if reel is None:
                continue
            seen_before = st["state"] == "have"
            new_vaults = add_to_vaults(session, reel, vault_ids, user.id)
            if new_vaults:
                if not seen_before:
                    seed_cards_for(session, reel, user.id)
                after_items_added(session, reel, new_vaults)
                added += 1
            else:
                already += 1
            continue
        if queued >= MAX_PER_IMPORT:
            over += 1
            continue
        reel = Reel(kind=e["t"], source_key=e["k"], url=e["u"], status="queued", current_step="fetch", source="import",
                    import_id=imp.id, features={"quick": True} if quick else None)
        try:
            with session.begin_nested():  # someone shared the same link a moment ago: count it as already saved
                session.add(reel)
                add_to_vaults(session, reel, vault_ids, user.id)
        except IntegrityError:
            lost += 1
            continue
        jobs.enqueue(session, reel.id, kind="quick_import" if quick else "process_reel", priority=jobs.IMPORT_PRIORITY)
        queued += 1
    imp.status, imp.mode, imp.vault_ids, imp.started_at = "running", mode, vault_ids, datetime.now(timezone.utc)
    imp.stats = {**(imp.stats or {}), "queued": queued, "added": added, "already": already + lost, "over_cap": over,
                 "kinds": sorted(wanted) if wanted is not None else None}
    imp.entries = []  # the links now live on as items; keep the row small
    session.commit()
    return progress(session, imp)


# ---------- progress / pause / resume / cancel ----------

def progress(session: Session, imp: Import) -> dict:
    """'312 imported · 40 ready · 272 waiting': counts of the items this import created, by state."""
    rows = session.execute(text(
        "SELECT status, (features->>'quick') = 'true' AS quick, count(*) FROM reels WHERE import_id = :i "
        "GROUP BY 1, 2"), {"i": imp.id}).all()
    c = {"queued": 0, "processing": 0, "ready": 0, "failed": 0, "quick_ready": 0}
    for status, quick, n in rows:
        c[status if status in c else "queued"] += n
        if status == "ready" and quick:
            c["quick_ready"] += n
    total = c["queued"] + c["processing"] + c["ready"] + c["failed"]
    state = imp.status
    if state == "running" and not (c["queued"] or c["processing"]):
        state = "done"
    stats = imp.stats or {}
    return {"id": imp.id, "status": state, "source": imp.source, "source_label": SOURCE_LABEL.get(imp.source, imp.source),
            "filename": imp.filename, "mode": imp.mode, "vault_ids": imp.vault_ids,
            "created_at": imp.created_at.isoformat() if imp.created_at else None,
            "started_at": imp.started_at.isoformat() if imp.started_at else None,
            "imported": total, "ready": c["ready"], "waiting": c["queued"], "processing": c["processing"],
            "failed": c["failed"], "quick_ready": c["quick_ready"], "added": stats.get("added", 0),
            "already": stats.get("already", 0), "over_cap": stats.get("over_cap", 0), "cancelled": stats.get("cancelled", 0)}


def _waiting_jobs(session: Session, import_id: int, status: str = "todo"):
    return session.execute(text(
        f"SELECT j.id, r.id FROM procrastinate_jobs j JOIN reels r ON r.id = (j.args->>'reel_id')::int "
        f"WHERE r.import_id = :i AND j.status = :s AND j.task_name IN {_JOB_TASKS}"), {"i": import_id, "s": status}).all()


def pause(session: Session, imp: Import) -> dict:
    """Hold the waiting items: their jobs move 100 years ahead (a manual Retry or Resume brings one back to now)."""
    if imp.status not in ("running", "paused"):
        raise HTTPException(status_code=409, detail="Only a running import can be paused.")
    session.execute(text(
        f"UPDATE procrastinate_jobs j SET scheduled_at = now() + interval '100 years' FROM reels r "
        f"WHERE r.id = (j.args->>'reel_id')::int AND r.import_id = :i AND j.status = 'todo' AND j.task_name IN {_JOB_TASKS}"),
        {"i": imp.id})
    imp.status = "paused"
    session.commit()
    return progress(session, imp)


def resume(session: Session, imp: Import) -> dict:
    if imp.status != "paused":
        raise HTTPException(status_code=409, detail="This import isn't paused.")
    session.execute(text(
        f"UPDATE procrastinate_jobs j SET scheduled_at = now() FROM reels r "
        f"WHERE r.id = (j.args->>'reel_id')::int AND r.import_id = :i AND j.status = 'todo' AND j.task_name IN {_JOB_TASKS}"),
        {"i": imp.id})
    imp.status = "running"
    session.commit()
    return progress(session, imp)


def cancel(session: Session, imp: Import) -> dict:
    """Stop the rest: items that are still waiting and never started leave the import's vaults (deleted when no other
    vault holds them); quick-imported items waiting for "Understand" go back to ready. Items already being processed
    or done are kept."""
    from app.vaults import discard_files, remove_from_vaults

    if imp.status not in ("running", "paused"):
        raise HTTPException(status_code=409, detail="This import has no queue to cancel.")
    jobs_by_reel: dict[int, list[int]] = {}
    for jid, rid in _waiting_jobs(session, imp.id):
        jobs_by_reel.setdefault(rid, []).append(jid)
    busy = {rid for _, rid in _waiting_jobs(session, imp.id, "doing")}
    waiting = session.scalars(select(Reel).where(Reel.import_id == imp.id, Reel.status == "queued")).all()
    removed, deleted = 0, []
    for reel in waiting:
        if reel.id in busy:
            continue
        for jid in jobs_by_reel.get(reel.id, []):
            session.execute(text("SELECT procrastinate_cancel_job_v1(:j, false, true)"), {"j": jid})
        if reel.processed_at is not None:  # quick-imported, queued for understanding: back to searchable-only
            reel.status, reel.current_step = "ready", None
            reel.features = {**(reel.features or {}), "quick": True}
            continue
        rid = reel.id
        if remove_from_vaults(session, reel, list(imp.vault_ids or [])):
            deleted.append(rid)
        else:  # someone else saved it meanwhile: it's theirs now, processed as a normal save
            reel.import_id, reel.source = None, "shared"
            jobs.enqueue(session, rid)
        removed += 1
    imp.status = "cancelled"
    imp.stats = {**(imp.stats or {}), "cancelled": (imp.stats or {}).get("cancelled", 0) + removed}
    session.commit()
    for rid in deleted:
        discard_files(rid)
    return progress(session, imp)


# ---------- quick import: fetch + index now, understand later ----------

def resume_step(kind: str, settings) -> str | None:
    """The first step of the normal pipeline that quick import didn't run (None: nothing left to do)."""
    from app.pipeline.registry import configured_steps

    return next((s.name for s in configured_steps(kind, settings) if s.name not in QUICK_STEPS), None)


def queue_understanding(session: Session, reel: Reel, settings, priority: int | None = jobs.IMPORT_PRIORITY) -> bool:
    """Send a quick-imported item through the rest of the pipeline (notes, checks, connections). False when it isn't
    one, or isn't ready yet."""
    feats = dict(reel.features or {})
    if not feats.get("quick") or reel.status != "ready":
        return False
    feats.pop("quick", None)
    reel.features = feats
    step = resume_step(reel.kind, settings)
    if step is None:
        return False
    reel.status, reel.current_step = "queued", step
    reel.error, reel.error_code, reel.error_detail = None, None, None
    jobs.enqueue(session, reel.id, priority=priority)
    return True


def understand_import(session: Session, imp: Import, settings) -> int:
    reels = session.scalars(select(Reel).where(Reel.import_id == imp.id, Reel.status == "ready",
                                               Reel.features["quick"].astext == "true")).all()
    n = sum(queue_understanding(session, r, settings) for r in reels)
    if n and imp.status in ("cancelled", "done"):
        imp.status = "running"
    session.commit()
    return n


def route_item(session: Session, kind: str, reel_id: int, deps):
    """For app.tasks: which job an item's job really is, and the deps to run it with. A quick-imported item that was
    never processed stays quick when retried (Retry queues a normal job); imported items get no notifier."""
    reel = session.get(Reel, reel_id)
    if reel is None:
        return kind, deps
    if (reel.features or {}).get("quick") and reel.processed_at is None:
        kind = "quick_import"
    if reel.import_id is not None and getattr(deps, "notifier", None) is not None:
        if dataclasses.is_dataclass(deps):
            deps = dataclasses.replace(deps, notifier=None)
        else:
            deps = copy.copy(deps)
            deps.notifier = None
    return kind, deps


def quick_process(session: Session, reel_id: int, deps) -> None:
    """Fetch and index one item (QUICK_STEPS that the config runs for its kind), mark it ready and flag it quick.
    Failures are recorded on the item exactly as the full pipeline records them; a rate limit retries itself."""
    from app.config import get_settings
    from app.pipeline.fetch import DownloadFailed, TemporaryFailure
    from app.pipeline.registry import StepContext, configured_steps
    from app.pipeline.steps import AUTO_RETRIES, error_code, error_detail, friendly_error

    reel = session.get(Reel, reel_id)
    if reel is None or (reel.status == "ready" and reel.current_step is None):
        return
    settings = get_settings()
    reel.status, reel.error, reel.error_code, reel.error_detail = "processing", None, None, None
    session.commit()
    done: set[str] = set()
    while True:
        plan = [s for s in configured_steps(reel.kind, settings) if s.name in QUICK_STEPS and s.name not in done]
        if not plan:
            break
        st = plan[0]
        reel = session.get(Reel, reel_id, populate_existing=True)
        if reel is None:  # deleted meanwhile
            shutil.rmtree(deps.storage.root / "reels" / str(reel_id), ignore_errors=True)
            return
        reel.current_step = st.name
        session.commit()
        try:
            t0 = time.monotonic()
            options = settings.pipeline.step(st.name)
            if st.applies_to(reel, options):
                st.run(StepContext(session=session, item=reel, storage=deps.storage, deps=deps, options=options,
                                   settings=settings))
            session.commit()
            done.add(st.name)
            log.info("quick %s %s %.1fs", reel_id, st.name, time.monotonic() - t0)
        except Exception as e:  # noqa: BLE001 — recorded on the item for the owner to see and retry
            session.rollback()
            reel = session.get(Reel, reel_id)
            if reel is None:
                return
            reel.status, reel.current_step = "failed", st.name
            reel.error = friendly_error(reel.kind, st.name, e, deps.storage.cookies_path.exists())[:2000]
            reel.error_detail, reel.error_code = error_detail(st.name, e), error_code(reel.kind, st.name, e)
            log.warning("quick %s failed at %s (%s): %s", reel_id, st.name, reel.error_code, reel.error_detail,
                        exc_info=not isinstance(e, DownloadFailed))
            if isinstance(e, TemporaryFailure):
                tries = (reel.features or {}).get("auto_retries", 0)
                if tries < AUTO_RETRIES:
                    delay = timedelta(minutes=10 * 2 ** tries)
                    reel.features = {**(reel.features or {}), "auto_retries": tries + 1}
                    jobs.enqueue(session, reel.id, kind="quick_import", run_after=datetime.now(timezone.utc) + delay)
                    reel.error = f"{reel.error} Retrying automatically in {int(delay.total_seconds() // 60)} min."
            session.commit()
            return
    reel.status, reel.current_step, reel.processed_at = "ready", None, datetime.now(timezone.utc)
    reel.features = {**{k: v for k, v in (reel.features or {}).items() if k != "auto_retries"}, "quick": True}
    session.commit()
