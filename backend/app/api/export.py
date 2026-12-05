"""Export the library (what the user can see in `scope`) as Markdown (Obsidian-friendly): Items/, Topics/, Digests/, Media/ and Pending.md.

- Items/: every processed item (one note each, with its key points, note, transcript, text, collections).
- Media/: the owner's own uploads (screenshots, screen recordings) and saved post images, embedded in the item notes;
  for other items their thumbnail. Downloaded videos (re-downloadable from the source) are left out.
- Pending.md: saves that aren't processed yet or failed — link, status and why — so nothing shared is lost.
The zip is written to a temporary file and streamed (uploads can be large), then deleted.
"""
import os
import re
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session
from app.models import Digest, Reel, Topic, TopicSynthesis, User
from app.vaults import personal_vault_id, resolve_scope, visible
from app.storage import Storage

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


def safe_name(s: str, limit: int = 80) -> str:
    s = re.sub(r'[\\/:*?"<>|#^\[\]]+', " ", s or "Untitled")
    # no trailing dots/spaces ("Write briefs..md"; Windows drops them) and no leading dot (hidden file)
    return re.sub(r"\s+", " ", s).strip()[:limit].strip(" .") or "Untitled"


def _yaml(v) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', "'") + '"'


def _collections(r: Reel, user_id: int | None = None) -> list[str]:
    return sorted(link.collection.name for link in r.collection_links
                  if link.source in ("user", "auto") and link.collection is not None
                  and (user_id is None or link.collection.user_id == user_id))


def item_note(r: Reel, names: dict[int, str], media: list[str] | None = None, user_id: int | None = None) -> str:
    fm = ["---", f"title: {_yaml(r.title or r.source_title or 'Untitled')}", f"kind: {r.kind}"]
    if r.url:
        fm.append(f"source: {r.url}")
    if r.creator:
        fm.append(f"creator: {_yaml('@' + r.creator.handle)}")
    fm.append(f"saved: {r.created_at.date().isoformat() if r.created_at else ''}")
    if r.tags:
        fm.append("tags: [" + ", ".join(_yaml(t) for t in r.tags) + "]")
    if cols := _collections(r, user_id):
        fm.append("collections: [" + ", ".join(_yaml(c) for c in cols) + "]")
    fm.append("---")
    out = ["\n".join(fm), f"# {r.title or r.source_title or 'Untitled'}"]
    if media:
        out.append("\n".join(f"![[{m}]]" for m in media))
    if r.topics:
        out.append("Topics: " + ", ".join(f"[[{safe_name(t.name)}]]" for t in r.topics))
    if r.summary:
        out.append(r.summary)
    if r.insights:
        out.append("## Key points\n" + "\n".join(f"- {i.text}" for i in r.insights))
    if note := r.note_of(user_id):
        out.append(f"## My note\n{note}")
    if r.screen_text:
        out.append(f"## On screen\n{r.screen_text}")
    if r.transcript_original:
        out.append(f"## Transcript\n{r.transcript_original}")
        if r.transcript_en and r.transcript_en != r.transcript_original:
            out.append(f"## Transcript (English)\n{r.transcript_en}")
    if r.body_text:
        out.append(f"## Text\n{r.body_text}")
    return "\n\n".join(out) + "\n"


def _media_files(r: Reel, storage: Storage) -> list[Path]:
    """The item's own media worth keeping: uploads (the only copy) and saved images; else its thumbnail."""
    rels: list[str] = list(r.images or [])
    if r.kind in ("video", "audio") and r.video_path and r.source_key.startswith(("vid:", "aud:")):
        rels.append(r.video_path)  # an uploaded screen recording / audio file: the only copy
    doc = (r.features or {}).get("document") or {}
    if r.kind == "document" and doc.get("path") and doc.get("origin") == "upload":
        rels.append(doc["path"])  # an uploaded document: the only copy
    if not rels and r.thumb_path:
        rels.append(r.thumb_path)
    return [p for p in (storage.absolute(x) for x in rels) if p.is_file()]


def pending_note(rows: list[Reel], user_id: int | None = None) -> str:
    out = ["# Not processed yet", "",
           "Saves that were still waiting or had failed when this export was made. Share the link again to retry.", ""]
    for r in rows:
        what = r.title or r.source_title or r.url or f"Item {r.id}"
        line = f"- **{what}** — {r.status}"
        if r.url and r.url != what:
            line += f" — {r.url}"
        if r.status == "failed" and r.error:
            line += f"\n  - {r.error}"
        if note := r.note_of(user_id):
            line += f"\n  - My note: {note}"
        out.append(line)
    return "\n".join(out) + "\n"


@router.get("/export.zip")
def export_zip(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Everything the user can see in `scope`, with their own notes and collections; topic syntheses and digests of
    the personal vault (or of the scope's vault)."""
    sc = resolve_scope(session, user, scope)
    vault_id = sc.vault_id or personal_vault_id(session, user.id)
    storage = Storage(get_settings().data_dir)
    everything = session.scalars(select(Reel).where(visible(sc)).order_by(Reel.created_at)).all()
    reels = [r for r in everything if r.status == "ready"]
    pending = [r for r in everything if r.status != "ready"]
    names: dict[int, str] = {}
    used: set[str] = set()
    for r in reels + [p for p in pending if _media_files(p, storage)]:
        base = safe_name(r.title or r.source_title or f"Item {r.id}")
        name, n = base, 2
        while name.lower() in used:
            name, n = f"{base} ({n})", n + 1
        used.add(name.lower())
        names[r.id] = name
    fd, tmp = tempfile.mkstemp(prefix="scrollback-export-", suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        media_of: dict[int, list[str]] = {}
        for r in reels + pending:
            files = _media_files(r, storage) if r.id in names else []
            for n, f in enumerate(files):
                arc = f"Media/{names[r.id]}/{n + 1:02d}{f.suffix.lower()}"
                z.write(f, arc, compress_type=zipfile.ZIP_STORED)  # images/videos are already compressed
                media_of.setdefault(r.id, []).append(arc)
        for r in reels:
            z.writestr(f"Items/{names[r.id]}.md", item_note(r, names, media_of.get(r.id), user.id))
        if pending:
            z.writestr("Pending.md", pending_note(pending, user.id))
        topic_files: set[str] = set()
        syntheses = {ts.topic_id: ts for ts in session.scalars(select(TopicSynthesis).where(
            TopicSynthesis.vault_id == vault_id))}
        exported = {r.id for r in reels}
        for t in session.scalars(select(Topic).order_by(Topic.name)):
            if not any(r.id in exported for r in t.reels) and t.id not in syntheses:
                continue  # nothing of this user's here
            fname, k = safe_name(t.name), 2
            while fname.lower() in topic_files:
                fname, k = f"{safe_name(t.name)} ({k})", k + 1
            topic_files.add(fname.lower())
            body = [f"# {t.name}"]
            if t.description:
                body.append(t.description)
            if ts := syntheses.get(t.id):
                cites = {c["n"]: names.get(c["reel_id"]) for c in (ts.citations or [])}
                syn = re.sub(r"\[(\d+)\]", lambda m: f"[[{cites[int(m.group(1))]}]]" if cites.get(int(m.group(1))) else m.group(0),
                             ts.markdown)
                body.append("## What you know\n" + syn)
            items = [names[r.id] for r in t.reels if r.id in names and r.status == "ready"]
            if items:
                body.append("## Saved\n" + "\n".join(f"- [[{n}]]" for n in items))
            z.writestr(f"Topics/{fname}.md", "\n\n".join(body) + "\n")
        for d in session.scalars(select(Digest).where(Digest.vault_id == vault_id).order_by(Digest.week_start)):
            cites = {c["n"]: names.get(c["reel_id"]) for c in (d.citations or [])}
            md = re.sub(r"\[(\d+)\]", lambda m: f"[[{cites[int(m.group(1))]}]]" if cites.get(int(m.group(1))) else m.group(0),
                        d.markdown)
            z.writestr(f"Digests/Week of {d.week_start.isoformat()}.md", f"# Week of {d.week_start.isoformat()}\n\n{md}\n")
    stamp = datetime.now().strftime("%Y-%m-%d")
    return FileResponse(tmp, media_type="application/zip", filename=f"scrollback-{stamp}.zip",
                        background=BackgroundTask(os.unlink, tmp))
