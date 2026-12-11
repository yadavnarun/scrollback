"""The library as an Obsidian vault: Markdown notes joined by [[wikilinks]], so Obsidian's graph view, backlinks and
search work on it. Used by the zip export (GET /api/export.zip) and by the live folder sync (`export.obsidian_dir`).

Layout (one namespace: every note name is unique across folders, so plain [[Name]] links resolve):
- Scrollback.md          an index: themes, counts, where things are
- Items/                 every processed save: summary, key points, your note, Deeper links, connections (typed),
                         themes, topics, names; transcript and text
- Deeper/                researched things (papers, people, tools, ideas, claims): cited note, facts, sources,
                         the saves that mention them and what each said, where they were found from
- Themes/                emergent themes (and sub-themes) with their saves
- Topics/                topics, with "What you know" and their saves
- Names/                 people, products and organisations named by two or more saves (and not researched)
- Digests/, Media/, Pending.md
"""
import collections
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Digest, Node, Reel, ReelLink, ReelNode, Theme, Topic, TopicSynthesis, theme_items

log = logging.getLogger("reel.obsidian")
MANIFEST = ".scrollback-sync.json"
KIND_LABEL = {"same_idea": "Same idea", "example_of": "Example", "builds_on": "Builds on", "contradicts": "Contradicts",
              "same_subject": "Same subject", "related": "Related"}
VERDICT = {"supports": "✅ checks out", "nuances": "🟡 more to it", "contradicts": "❌ sources disagree",
           "unclear": "❔ not covered by sources"}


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


class Names:
    """Unique note names across the whole vault (Obsidian resolves [[Name]] by file name)."""

    def __init__(self):
        self.used: set[str] = set()

    def take(self, base: str, suffix: str = "") -> str:
        base = safe_name(base)
        name = base
        if name.lower() in self.used and suffix:
            name = f"{base} ({suffix})"
        n = 2
        while name.lower() in self.used:
            name, n = f"{base} ({suffix + ' ' if suffix else ''}{n})", n + 1
        self.used.add(name.lower())
        return name


@dataclass
class Vault:
    notes: dict[str, str] = field(default_factory=dict)   # path -> markdown
    files: dict[str, Path] = field(default_factory=dict)  # path -> file on disk (media)


def _link(name: str | None) -> str:
    return f"[[{name}]]" if name else ""


def _cite_links(md: str, sources: list[dict]) -> str:
    """[n] → [n](url) so citations stay clickable outside the app."""
    urls = {s.get("n", i): s.get("url") for i, s in enumerate(sources or [], 1)}
    return re.sub(r"\[(\d{1,2})\](?!\()", lambda m: f"[{m.group(1)}]({urls[int(m.group(1))]})" if urls.get(int(m.group(1))) else m.group(0), md)


def build_vault(session: Session, user_id: int, reels_all: list[Reel], vault_id: int, storage=None) -> Vault:
    from app.connect import link_kind

    v = Vault()
    names = Names()
    reels = [r for r in reels_all if r.status == "ready"]
    pending = [r for r in reels_all if r.status != "ready"]
    media_files = {r.id: _media_files(r, storage) if storage else [] for r in reels_all}
    item: dict[int, str] = {}
    for r in reels + [p for p in pending if media_files.get(p.id)]:
        item[r.id] = names.take(r.title or r.source_title or f"Item {r.id}")
    ids = [r.id for r in reels]

    topics = [t for t in session.scalars(select(Topic).order_by(Topic.name))]
    syntheses = {ts.topic_id: ts for ts in session.scalars(select(TopicSynthesis).where(TopicSynthesis.vault_id == vault_id))}
    exported = set(ids)
    topic_name = {t.id: names.take(t.name) for t in topics
                  if any(r.id in exported for r in t.reels) or t.id in syntheses}

    themes = list(session.scalars(select(Theme).where(Theme.user_id == user_id).order_by(Theme.level, Theme.size.desc())))
    members: dict[int, list[int]] = collections.defaultdict(list)
    for tid, rid in session.execute(select(theme_items.c.theme_id, theme_items.c.reel_id)
                                    .where(theme_items.c.theme_id.in_([t.id for t in themes] or [-1]))):
        if rid in exported:
            members[tid].append(rid)
    theme_name = {t.id: names.take(t.name, "theme") for t in themes if members[t.id]}
    themes_of: dict[int, list[int]] = collections.defaultdict(list)
    for t in themes:
        if t.id in theme_name:
            for rid in members[t.id]:
                themes_of[rid].append(t.id)

    mentions = list(session.scalars(select(ReelNode).where(ReelNode.reel_id.in_(ids or [-1])).order_by(ReelNode.position)))
    research = {n.id: n for n in session.scalars(select(Node).where(Node.id.in_({m.node_id for m in mentions} or {-1}),
                                                                    Node.status == "ready"))}
    node_name = {nid: names.take(n.name, "deeper") for nid, n in research.items()}
    researched_names = {n.name.lower() for n in research.values()}

    by_name: dict[str, list[int]] = collections.defaultdict(list)
    shown: dict[str, str] = {}
    for r in reels:
        for e in (r.features or {}).get("entities") or []:
            shown.setdefault(e.lower(), e)
            if r.id not in by_name[e.lower()]:
                by_name[e.lower()].append(r.id)
    name_note = {k: names.take(shown[k], "name") for k, rs in by_name.items() if len(rs) >= 2 and k not in researched_names}

    links: dict[int, list[tuple[int, str, str]]] = collections.defaultdict(list)
    for link in session.scalars(select(ReelLink).where(ReelLink.reel_id.in_(ids or [-1]), ReelLink.other_id.in_(ids or [-1]))):
        k = link_kind(link)
        links[link.reel_id].append((link.other_id, k, link.reason))
        links[link.other_id].append((link.reel_id, k, link.reason))

    # ---- media ----
    media_of: dict[int, list[str]] = {}
    for r in reels_all:
        for n, f in enumerate(media_files.get(r.id) or []):
            if r.id in item:
                arc = f"Media/{item[r.id]}/{n + 1:02d}{f.suffix.lower()}"
                v.files[arc] = f
                media_of.setdefault(r.id, []).append(arc)

    # ---- items ----
    for r in reels:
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
        if themes_of[r.id]:
            fm.append("themes: [" + ", ".join(_yaml(theme_name[t]) for t in themes_of[r.id]) + "]")
        fm.append("---")
        out = ["\n".join(fm), f"# {r.title or r.source_title or 'Untitled'}"]
        if media_of.get(r.id):
            out.append("\n".join(f"![[{m}]]" for m in media_of[r.id]))
        meta = []
        if r.topics:
            meta.append("Topics: " + ", ".join(_link(topic_name.get(t.id)) or t.name for t in r.topics))
        if themes_of[r.id]:
            meta.append("Themes: " + ", ".join(_link(theme_name[t]) for t in themes_of[r.id]))
        ents = [e for e in (r.features or {}).get("entities") or []]
        if ents:
            meta.append("Names: " + ", ".join(_link(name_note.get(e.lower()) or node_name.get(_node_by_name(research, e)))
                                              or e for e in ents))
        if meta:
            out.append("\n".join(meta))
        if r.summary:
            out.append(r.summary)
        if r.insights:
            out.append("## Key points\n" + "\n".join(f"- {i.text}" for i in r.insights))
        if note := r.note_of(user_id):
            out.append(f"## My note\n{note}")
        mine = [m for m in mentions if m.reel_id == r.id and m.node_id in research]
        if mine:
            lines = []
            for m in mine:
                n = research[m.node_id]
                line = f"- {_link(node_name[n.id])} — {(n.summary or '').strip()}"
                line = re.sub(r"\s*\[\d+\]", "", line)
                if m.check and m.check.get("verdict") in VERDICT and m.check.get("note"):
                    line += f"\n  - {VERDICT[m.check['verdict']]}: {re.sub(r'\s*\[\d+\]', '', m.check['note'])}"
                lines.append(line)
            out.append("## Deeper\n" + "\n".join(lines))
        if links.get(r.id):
            out.append("## Connected\n" + "\n".join(f"- {KIND_LABEL.get(k, 'Related')}: {_link(item.get(o))} — {reason}"
                                                     for o, k, reason in links[r.id] if o in item))
        if r.screen_text:
            out.append(f"## On screen\n{r.screen_text}")
        if r.transcript_original:
            out.append(f"## Transcript\n{r.transcript_original}")
            if r.transcript_en and r.transcript_en != r.transcript_original:
                out.append(f"## Transcript (English)\n{r.transcript_en}")
        if r.body_text:
            out.append(f"## Text\n{r.body_text}")
        v.notes[f"Items/{item[r.id]}.md"] = "\n\n".join(out) + "\n"

    if pending:
        v.notes["Pending.md"] = pending_note(pending, user_id)

    # ---- Deeper ----
    for nid, n in research.items():
        fm = ["---", "type: deeper", f"kind: {n.kind}", f"name: {_yaml(n.name)}"]
        paper = (n.meta or {}).get("paper") or {}
        if paper.get("doi"):
            fm.append(f"doi: {paper['doi']}")
        if paper.get("year"):
            fm.append(f"year: {paper['year']}")
        if n.researched_at:
            fm.append(f"researched: {n.researched_at.date().isoformat()}")
        fm.append("---")
        out = ["\n".join(fm), f"# {n.name}"]
        if n.body:
            out.append(_cite_links(n.body, n.sources))
        if n.facts:
            out.append("## Worth remembering\n" + "\n".join(f"- {f['text']}" for f in n.facts))
        ms = [m for m in mentions if m.node_id == nid and m.reel_id in item]
        if ms:
            lines = []
            for m in ms:
                line = f"- {_link(item[m.reel_id])}"
                if m.mention:
                    line += f": “{m.mention}”"
                if m.check and m.check.get("verdict") in VERDICT:
                    line += f" — {VERDICT[m.check['verdict']]}"
                lines.append(line)
            out.append("## Mentioned in\n" + "\n".join(lines))
        parents = {m.via_node_id for m in ms if m.via_node_id in node_name}
        if parents:
            out.append("Found from " + ", ".join(_link(node_name[p]) for p in parents))
        children = {m.node_id for m in mentions if m.via_node_id == nid and m.node_id in node_name}
        if children:
            out.append("## Found by going deeper\n" + "\n".join(f"- {_link(node_name[c])}" for c in sorted(children)))
        if n.leads:
            out.append("## Leads\n" + "\n".join(f"- {l['name']} ({l['kind']}) — {l.get('why') or ''}".rstrip(" —") for l in n.leads))
        if n.sources:
            out.append("## Sources\n" + "\n".join(f"{s.get('n', i)}. [{s['title']}]({s['url']})" for i, s in enumerate(n.sources, 1) if s.get("url")))
        v.notes[f"Deeper/{node_name[nid]}.md"] = "\n\n".join(out) + "\n"

    # ---- themes ----
    for t in themes:
        if t.id not in theme_name:
            continue
        out = ["---", "type: theme", f"level: {t.level}", "---", f"# {t.name}"]
        if t.parent_id and t.parent_id in theme_name:
            out.append(f"Part of {_link(theme_name[t.parent_id])}")
        if t.description:
            out.append(t.description)
        subs = [s for s in themes if s.parent_id == t.id and s.id in theme_name]
        if subs:
            out.append("## Sub-themes\n" + "\n".join(f"- {_link(theme_name[s.id])}" for s in subs))
        out.append("## Saves\n" + "\n".join(f"- {_link(item[r])}" for r in members[t.id] if r in item))
        v.notes[f"Themes/{theme_name[t.id]}.md"] = "\n\n".join(out[:4] and ["\n".join(out[:4])] + out[4:]) + "\n"

    # ---- topics ----
    for t in topics:
        if t.id not in topic_name:
            continue
        body = [f"# {t.name}"]
        if t.description:
            body.append(t.description)
        if ts := syntheses.get(t.id):
            cites = {c["n"]: item.get(c["reel_id"]) for c in (ts.citations or [])}
            body.append("## What you know\n" + re.sub(
                r"\[(\d+)\]", lambda m: f"[[{cites[int(m.group(1))]}]]" if cites.get(int(m.group(1))) else m.group(0), ts.markdown))
        saved = [item[r.id] for r in t.reels if r.id in item and r.status == "ready"]
        if saved:
            body.append("## Saved\n" + "\n".join(f"- [[{n}]]" for n in saved))
        v.notes[f"Topics/{topic_name[t.id]}.md"] = "\n\n".join(body) + "\n"

    # ---- names ----
    for k, nm in name_note.items():
        v.notes[f"Names/{nm}.md"] = (f"---\ntype: name\n---\n\n# {shown[k]}\n\nNamed in:\n"
                                     + "\n".join(f"- {_link(item[r])}" for r in by_name[k] if r in item) + "\n")

    # ---- digests ----
    for d in session.scalars(select(Digest).where(Digest.vault_id == vault_id).order_by(Digest.week_start)):
        cites = {c["n"]: item.get(c["reel_id"]) for c in (d.citations or [])}
        md = re.sub(r"\[(\d+)\]", lambda m: f"[[{cites[int(m.group(1))]}]]" if cites.get(int(m.group(1))) else m.group(0), d.markdown)
        v.notes[f"Digests/Week of {d.week_start.isoformat()}.md"] = f"# Week of {d.week_start.isoformat()}\n\n{md}\n"

    # ---- index ----
    tops = [t for t in themes if t.level == 1 and t.id in theme_name]
    idx = ["# Scrollback", f"{len(reels)} saves · {len(research)} researched things · {len(tops)} themes", ""]
    if tops:
        idx.append("## Themes\n" + "\n".join(
            f"- {_link(theme_name[t.id])} ({len(members[t.id])})" + "".join(
                f"\n  - {_link(theme_name[s.id])}" for s in themes if s.parent_id == t.id and s.id in theme_name)
            for t in tops))
    idx.append("Folders: Items (your saves), Deeper (what they mention, researched), Themes, Topics, Names, Digests.\n"
               "Open the graph view to see how it all connects.")
    v.notes["Scrollback.md"] = "\n\n".join(idx) + "\n"
    return v


def _node_by_name(research: dict[int, Node], name: str) -> int | None:
    low = name.lower()
    return next((nid for nid, n in research.items() if n.name.lower() == low), None)


def _media_files(r: Reel, storage) -> list[Path]:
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


# ---------- live folder sync ----------

def _hash(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:24]


def sync_folder(v: Vault, root: Path) -> dict:
    """Write the vault into `root` (e.g. a folder inside your Obsidian vault). Only touches files it wrote itself
    (tracked in .scrollback-sync.json): a note you edited in Obsidian is left alone, and files of yours are never
    deleted. Returns counts."""
    root.mkdir(parents=True, exist_ok=True)
    mpath = root / MANIFEST
    try:
        manifest: dict[str, str] = json.loads(mpath.read_text())
    except (OSError, ValueError):
        manifest = {}
    written = skipped = removed = 0
    new_manifest: dict[str, str] = {}
    wanted: dict[str, bytes | Path] = {**{k: s.encode() for k, s in v.notes.items()}, **v.files}
    for rel, content in wanted.items():
        dest = root / rel
        data = content if isinstance(content, bytes) else None
        h = _hash(data) if data is not None else f"file:{content.stat().st_size}:{int(content.stat().st_mtime)}"
        if dest.exists():
            if rel not in manifest:
                skipped += 1  # a file of yours with the same name: never overwrite
                continue
            if data is not None and manifest[rel] != _hash(dest.read_bytes()):
                skipped += 1  # you edited it in Obsidian: keep your version
                new_manifest[rel] = manifest[rel]
                continue
            if manifest[rel] == h:
                new_manifest[rel] = h
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_bytes(data if data is not None else content.read_bytes())
        os.replace(tmp, dest)
        new_manifest[rel] = h if data is None else _hash(data)
        written += 1
    for rel, h in manifest.items():
        if rel in wanted:
            continue
        p = root / rel
        if p.exists() and (h.startswith("file:") or _hash(p.read_bytes()) == h):
            p.unlink()  # gone from the library and untouched since we wrote it
            removed += 1
            try:
                p.parent.rmdir()  # only if now empty
            except OSError:
                pass
        elif p.exists():
            new_manifest[rel] = h  # edited by you: keep tracking, never delete
    mpath.write_text(json.dumps(new_manifest, indent=0, sort_keys=True))
    return {"written": written, "kept_yours": skipped, "removed": removed, "total": len(wanted)}


def sync_obsidian(session: Session) -> dict | None:
    """The hourly / on-demand sync for the instance owner, when `export.obsidian_dir` is set."""
    from app.config import get_settings
    from app.storage import Storage
    from app.vaults import instance_owner_id, personal_vault_id, resolve_scope, visible

    s = get_settings()
    target = s.export.resolved_obsidian_dir()
    if target is None:
        return None
    uid = instance_owner_id(session)
    sc = resolve_scope(session, uid)
    reels = list(session.scalars(select(Reel).where(visible(sc)).order_by(Reel.created_at)))
    v = build_vault(session, uid, reels, personal_vault_id(session, uid), Storage(s.data_dir))
    res = sync_folder(v, target)
    log.info("obsidian sync to %s: %s", target, res)
    return res
