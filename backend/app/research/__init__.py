"""Deeper: every save is a seed. Pick what it mentions (papers, people, tools, concepts, claims…), look each up on the
web, and write a cited note — a *node* — that hangs off the save. Nodes are shared: two saves that mention the same
paper meet at one node. Any node can be expanded again ("Go deeper"), growing the graph from its leads.

Flow for one save (`research_item`):
  plan (fast LLM: what's worth looking up) → for each seed: reuse a fresh node with the same key, else gather sources
  (paper index + web search + reading the pages with the normal link reader) → write (LLM, `research.writer`, fast by
  default: cited note, facts, how the sources compare with what the save said, leads) → link → re-index the save so
  Search and Ask find it. Seeds are gathered and written side by side (`research.concurrency` at once, on a small
  thread pool); every database read and write stays on the job thread. Calls per save: 1 plan + at most
  `max_nodes` notes.

Jobs: `research:<item id>` and `research_node:<node id>` (app.jobs), low priority so saves are never kept waiting.
Config: the `research` section (mode auto/manual/off, limits, search engine). See docs/research.md.
"""
import logging
import re
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Node, Reel, ReelNode

log = logging.getLogger("reel.research")

KINDS = ("paper", "book", "person", "organization", "tool", "concept", "claim", "event", "place", "media")
VERDICTS = ("supports", "nuances", "contradicts", "unclear")
SOURCE_CHARS = 6000          # per source, into the note prompt
ITEM_CHARS = 9000            # the save's text, into the plan prompt
SKIP_HOSTS = ("instagram.com", "tiktok.com", "facebook.com", "x.com", "twitter.com", "pinterest.", "linkedin.com",
              "youtube.com", "youtu.be", "reddit.com", "quora.com")  # feeds and walls: rarely a primary source


ENCYCLOPEDIC = ("person", "organization", "tool", "place", "event", "book", "media")


def _title_matches(name: str, title: str) -> bool:
    a, b = re.sub(r"[^a-z0-9]+", " ", name.lower()).split(), re.sub(r"[^a-z0-9]+", " ", title.lower()).split()
    return bool(a) and (set(a) <= set(b) or set(b) <= set(a))


@dataclass
class Seed:
    name: str
    kind: str
    mention: str = ""
    query: str = ""
    identifier: str = ""


@dataclass
class Source:
    title: str
    url: str
    text: str
    site: str = ""


@dataclass
class Gathered:
    sources: list[Source]
    key: str | None = None            # a stronger identity found while gathering (doi:, arxiv:, wiki:)
    meta: dict = field(default_factory=dict)


# ---------- the AI + web parts (swappable in tests) ----------

PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["things"],
    "properties": {"things": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["name", "kind", "mention", "query", "identifier"],
        "properties": {"name": {"type": "string"}, "kind": {"type": "string", "enum": list(KINDS)},
                       "mention": {"type": "string"}, "query": {"type": "string"},
                       "identifier": {"type": "string"}}}}},
}
NODE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["found", "name", "summary", "body", "facts", "check", "leads"],
    "properties": {
        "found": {"type": "boolean"}, "name": {"type": "string"}, "summary": {"type": "string"},
        "body": {"type": "string"},
        "facts": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                              "required": ["text", "source"],
                                              "properties": {"text": {"type": "string"}, "source": {"type": "integer"}}}},
        "check": {"type": "object", "additionalProperties": False, "required": ["verdict", "note"],
                  "properties": {"verdict": {"type": "string", "enum": list(VERDICTS)}, "note": {"type": "string"}}},
        "leads": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                              "required": ["name", "kind", "why"],
                                              "properties": {"name": {"type": "string"},
                                                             "kind": {"type": "string", "enum": list(KINDS)},
                                                             "why": {"type": "string"}}}},
    },
}


class Researcher:
    """LLM planning/writing + web gathering. Tests pass a fake with the same three methods."""

    def __init__(self, searcher=None, web=None, wiki=None, studies=None, papers=None):
        from app.research import search as _s

        self._searcher, self._web = searcher, web
        self.wiki = wiki or _s.wikipedia_search            # fallback when web search comes back thin
        self.studies = studies or _s.openalex_search       # research abstracts, for claims
        self.papers = papers or _s.openalex_lookup         # one identified paper

    @property
    def searcher(self):
        if self._searcher is None:
            from app.research.search import configured_searcher

            return configured_searcher()  # follows config changes
        return self._searcher

    @property
    def web(self):
        if self._web is None:
            from app.pipeline.fetchers import WebFetcher

            self._web = WebFetcher()
        return self._web

    def plan(self, item_text: str, max_nodes: int, parent: dict | None = None) -> list[Seed]:
        from app.ai import structured
        from app.prompts import render

        data = structured(render("research_plan", item=item_text, max_nodes=max_nodes, parent=parent), PLAN_SCHEMA,
                          task="fast", system=render("research_plan_system"), timeout=180)
        seeds = []
        for t in data.get("things") or []:
            name = (t.get("name") or "").strip()
            if name and t.get("kind") in KINDS:
                seeds.append(Seed(name[:200], t["kind"], (t.get("mention") or "").strip(),
                                  (t.get("query") or name).strip(), (t.get("identifier") or "").strip()))
        return seeds[:max_nodes]

    def gather(self, seed: Seed, n: int) -> Gathered:
        out = Gathered([])
        seen: set[str] = set()
        if seed.kind == "paper":
            doi = _doi(seed.identifier)
            work = self.papers(seed.name, doi=doi)
            if work:
                out.meta = {"paper": work}
                out.key = (f"doi:{work['doi'].lower()}" if work.get("doi") else
                           f"arxiv:{work['arxiv']}" if work.get("arxiv") else f"openalex:{work['openalex_id']}")
                lines = [work["title"], ", ".join(work.get("authors") or []),
                         " · ".join(str(x) for x in (work.get("venue"), work.get("year")) if x),
                         f"Cited by {work['cited_by']}" if work.get("cited_by") is not None else "",
                         work.get("abstract") or ""]
                out.sources.append(Source(work["title"], work.get("url") or "", "\n".join(x for x in lines if x),
                                          "openalex.org"))
                seen.add(_canon(work.get("url") or ""))
                if work.get("arxiv"):  # the full paper beats any write-up of it
                    self._read(f"https://arxiv.org/abs/{work['arxiv']}", out, seen)
        if seed.identifier.startswith("http"):
            self._read(seed.identifier, out, seen)
        if seed.kind in ENCYCLOPEDIC:  # a named thing: its encyclopedia article is the best first source
            for h in self.wiki(seed.name)[:1]:
                if _title_matches(seed.name, h.title):
                    self._read(h.url, out, seen)
        try:
            hits = self.searcher.search(seed.query or seed.name, n + 4)
        except Exception:  # noqa: BLE001 — search engines come and go; research what we have
            log.warning("search failed for %r", seed.query, exc_info=True)
            hits = []
        for h in hits:
            if len(out.sources) >= n + (1 if out.meta.get("paper") else 0):
                break
            host = (urlsplit(h.url).hostname or "").lower()
            if any(s in host for s in SKIP_HOSTS) or _canon(h.url) in seen:
                continue
            if not self._read(h.url, out, seen) and h.snippet:
                out.sources.append(Source(h.title, h.url, h.snippet, host))
                seen.add(_canon(h.url))
        if len(out.sources) < n and seed.kind not in ("claim", "paper"):
            # web search is flaky (engines throttle and change); Wikipedia's own search always answers
            for h in self.wiki(seed.name if seed.kind != "concept" else seed.query or seed.name):
                self._read(h.url, out, seen)
        if seed.kind == "claim" and len(out.sources) < n + 1:
            # what research says about it: abstracts of the most relevant studies
            for w in self.studies(seed.query or seed.name, 2):
                if _canon(w["url"] or "") in seen:
                    continue
                meta = " · ".join(str(x) for x in (w.get("year"), f"cited by {w['cited_by']}" if w.get("cited_by") is not None else None) if x)
                out.sources.append(Source(w["title"], w["url"] or "", f"{w['title']} ({meta})\n{w['abstract']}"[:SOURCE_CHARS], "openalex.org"))
                seen.add(_canon(w["url"] or ""))
        if out.key is None:
            out.key = next((k for s in out.sources if (k := _wiki_key(s.url))), None)
        return out

    def _read(self, url: str, out: Gathered, seen: set[str]) -> bool:
        if _canon(url) in seen:
            return True
        try:
            with tempfile.TemporaryDirectory(prefix="sb-research-") as tmp:
                r = self.web.download(url, Path(tmp), None)
        except Exception as e:  # noqa: BLE001 — one unreadable page shouldn't stop the note
            log.info("research: couldn't read %s (%s)", url, e)
            return False
        if r.kind in ("audio", "video") or not (r.body_text or "").strip():
            return False
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        out.sources.append(Source((r.title or host)[:300], url, r.body_text.strip()[:SOURCE_CHARS], host))
        seen.add(_canon(url))
        return True

    def write(self, seed: Seed, sources: list[Source]) -> dict:
        from app.ai import structured
        from app.prompts import render

        return structured(render("research_node", seed=seed, sources=sources), NODE_SCHEMA,
                          task=get_settings().research.writer, system=render("research_node_system"), timeout=300)


# ---------- identity ----------

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:120]


def _canon(url: str) -> str:
    u = urlsplit(url or "")
    return f"{(u.hostname or '').lower().removeprefix('www.').removeprefix('m.')}{u.path.rstrip('/')}"


def _doi(s: str) -> str | None:
    m = re.search(r"(10\.\d{4,9}/[^\s\"<>]+)", s or "")
    return m.group(1).rstrip(".,);").lower() if m else None


def _wiki_key(url: str) -> str | None:
    u = urlsplit(url or "")
    m = re.match(r"^([a-z\-]+)\.(?:m\.)?wikipedia\.org$", (u.hostname or "").lower())
    if not m or not u.path.startswith("/wiki/"):
        return None
    return f"wiki:{m.group(1)}:{unquote(u.path[6:]).replace(' ', '_').lower()}"


def seed_key(seed: Seed) -> str:
    """Identity before any lookup: an explicit DOI/arXiv id, else kind + name."""
    if (d := _doi(seed.identifier)):
        return f"doi:{d}"
    if (m := re.search(r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:)\s*([\w.\-/]+?)(?:v\d+)?(?:\.pdf)?$", seed.identifier, re.I)):
        return f"arxiv:{m.group(1).lower()}"
    if (w := _wiki_key(seed.identifier)):
        return w
    return f"{seed.kind}:{_slug(seed.name)}"


# ---------- the save as text ----------

def item_text(reel: Reel) -> str:
    parts = [f"Title: {reel.title or reel.source_title or ''}", f"Kind: {reel.kind}"]
    if reel.summary:
        parts.append(f"Summary: {reel.summary}")
    if reel.insights:
        parts.append("Key points:\n" + "\n".join(f"- {i.text}" for i in sorted(reel.insights, key=lambda i: i.position)))
    if reel.caption:
        parts.append(f"Caption: {reel.caption}")
    for label, text in (("Transcript", reel.transcript_en or reel.transcript_original), ("On screen", reel.screen_text),
                        ("Text", reel.body_text)):
        if text:
            parts.append(f"{label}: {text}")
    return "\n\n".join(parts)[:ITEM_CHARS]


def node_text(node: Node) -> str:
    return "\n\n".join(x for x in (f"Title: {node.name}", f"Kind: {node.kind}", node.summary, node.body,
                                   "Related: " + "; ".join(f"{l['name']} ({l['kind']})" for l in node.leads or [])) if x)


# ---------- status on the save ----------

def _set_status(reel: Reel, status: str, **extra) -> None:
    reel.features = {**(reel.features or {}),
                     "research": {**((reel.features or {}).get("research") or {}), "status": status,
                                  "at": datetime.now(timezone.utc).isoformat(), **extra}}


def research_status(reel: Reel) -> dict | None:
    return (reel.features or {}).get("research")


# ---------- one node ----------

def _fresh(node: Node | None) -> bool:
    if node is None or node.status != "ready" or node.researched_at is None:
        return False
    return node.researched_at > datetime.now(timezone.utc) - timedelta(days=get_settings().research.refresh_days)


def _find(session: Session, key: str) -> Node | None:
    return session.scalar(select(Node).where(Node.key == key))


def _web_url(url: str | None) -> str | None:
    """http(s) links only: source URLs come from third-party search results and are opened by the app."""
    url = (url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else None


def _sources_out(sources: list[Source]) -> list[dict]:
    return [{"n": i + 1, "title": s.title, "url": _web_url(s.url), "site": s.site} for i, s in enumerate(sources)]


def _reusable(session: Session, seed: Seed, gathered: Gathered) -> Node | None:
    """A fresh node found under the stronger identity gathering turned up (the paper's DOI, the Wikipedia article)."""
    if gathered.key and gathered.key != seed_key(seed) and _fresh(existing := _find(session, gathered.key)):
        return existing
    return None


def _store(session: Session, seed: Seed, gathered: Gathered, note: dict) -> tuple[Node | None, dict | None]:
    """Save a written note as the seed's node (new, or refreshing the stale one)."""
    if not note.get("found", True) or not (note.get("body") or "").strip():
        return None, None
    key = seed_key(seed)
    node = _find(session, key)
    final_key = gathered.key or key
    if (same := _find(session, final_key)) is not None:
        node = same
    elif node is not None:
        node.key = final_key  # the stale node under the name key gets its stronger identity
    else:
        node = Node(key=final_key, kind=seed.kind, name=seed.name)
        session.add(node)
    n = len(gathered.sources)
    node.name = (note.get("name") or seed.name).strip()[:300]
    node.summary = (note.get("summary") or "").strip() or None
    node.body = note["body"].strip()
    node.facts = [{"text": f["text"].strip(), "source": f["source"] if 1 <= f.get("source", 0) <= n else None}
                  for f in note.get("facts") or [] if (f.get("text") or "").strip()][:8]
    node.sources = _sources_out(gathered.sources)
    node.leads = [{"name": l["name"].strip(), "kind": l["kind"], "why": (l.get("why") or "").strip()}
                  for l in note.get("leads") or [] if (l.get("name") or "").strip() and l.get("kind") in KINDS][:6]
    node.meta = {**(node.meta or {}), **gathered.meta}
    node.status, node.error, node.researched_at = "ready", None, datetime.now(timezone.utc)
    session.flush()
    check = note.get("check") or None
    if check and check.get("verdict") not in VERDICTS:
        check = None
    return node, check


def research_seeds(session: Session, seeds: list[Seed], researcher, n_sources: int,
                   found: Callable[[int, Seed, Node, dict | None], None], workers: int | None = None) -> None:
    """Research several seeds side by side and call `found(index, seed, node, check)` for each node, on this thread,
    as it is ready. Gathering (web, paper index) and writing (one AI call per seed) run on a pool of `workers`
    (research.concurrency) threads; finding, reusing and storing nodes stays here, on the job's database session.
    A seed that fails is logged and skipped. Seeds naming the same thing are researched once."""
    workers = max(1, workers or get_settings().research.concurrency)
    todo: list[tuple[int, Seed]] = []
    keys: set[str] = set()
    for i, seed in enumerate(seeds):
        key = seed_key(seed)
        if key in keys:
            continue
        keys.add(key)
        if _fresh(node := _find(session, key)):
            found(i, seed, node, None)
        else:
            todo.append((i, seed))
    if not todo:
        return

    def failed(seed: Seed, what: str) -> None:
        log.warning("research: %s %r failed", what, seed.name, exc_info=True)
        session.rollback()

    with ThreadPoolExecutor(max_workers=min(workers, len(todo)), thread_name_prefix="research") as pool:
        gathering = {pool.submit(researcher.gather, seed, n_sources): (i, seed) for i, seed in todo}
        writing = {}
        for fut in as_completed(gathering):
            i, seed = gathering[fut]
            try:
                gathered = fut.result()
                if (existing := _reusable(session, seed, gathered)) is not None:
                    found(i, seed, existing, None)
                    continue
            except Exception:  # noqa: BLE001 — one thing failing shouldn't lose the others
                failed(seed, "gathering")
                continue
            if gathered.sources:
                writing[pool.submit(researcher.write, seed, gathered.sources)] = (i, seed, gathered)
        for fut in as_completed(writing):
            i, seed, gathered = writing[fut]
            try:
                node, check = _store(session, seed, gathered, fut.result())
                if node is not None:
                    found(i, seed, node, check)
            except Exception:  # noqa: BLE001
                failed(seed, "writing")


def _link(session: Session, reel_id: int, node: Node, position: int, mention: str, check: dict | None,
          via: int | None = None) -> None:
    link = session.get(ReelNode, (reel_id, node.id))
    if link is None:
        session.add(ReelNode(reel_id=reel_id, node_id=node.id, position=position, mention=mention or None,
                             check=check, via_node_id=via))
    else:
        link.mention = mention or link.mention
        link.check = check or link.check
    session.flush()


def _reindex(session: Session, reel: Reel, embedder) -> None:
    if embedder is None:
        return
    from app.pipeline.index import index_step

    try:
        index_step(session, reel, embedder)
    except Exception:  # noqa: BLE001 — search freshness is a bonus
        log.exception("research: re-index failed for %s", reel.id)


# ---------- jobs ----------

def research_item(session: Session, reel_id: int, researcher, embedder=None) -> int:
    """Research one save. Returns how many nodes it has afterwards."""
    reel = session.get(Reel, reel_id)
    if reel is None or reel.status != "ready":
        return 0
    cfg = get_settings().research
    _set_status(reel, "running")
    session.commit()
    try:
        seeds = researcher.plan(item_text(reel), cfg.max_nodes)
        start = session.scalar(select(func.coalesce(func.max(ReelNode.position), -1)).where(ReelNode.reel_id == reel.id)) + 1

        def found(i: int, seed: Seed, node: Node, check: dict | None) -> None:
            _link(session, reel_id, node, start + i, seed.mention, check)
            session.commit()  # each node shows up as soon as it's written

        research_seeds(session, seeds, researcher, cfg.sources_per_node, found)
        reel = session.get(Reel, reel_id)
    except Exception as e:
        session.rollback()
        reel = session.get(Reel, reel_id)
        _set_status(reel, "failed", error=str(e)[:300])
        session.commit()
        raise
    count = session.scalar(select(func.count()).select_from(ReelNode).where(ReelNode.reel_id == reel.id)) or 0
    _reindex(session, reel, embedder)
    _set_status(reel, "done", count=count)
    session.commit()
    return count


def research_node(session: Session, node_id: int, researcher, embedder=None) -> int:
    """Go deeper from a node: research its leads (or a fresh plan from its note) and hang the results off every save
    the node hangs off. Returns how many new nodes it found."""
    node = session.get(Node, node_id)
    if node is None or node.status != "ready":
        return 0
    cfg = get_settings().research
    node.meta = {**(node.meta or {}), "expanding": True}
    session.commit()
    try:
        seeds = [Seed(l["name"], l["kind"], l.get("why") or "", l["name"] + ("" if l["kind"] in ("concept", "claim")
                                                                              else f" {l['kind']}"))
                 for l in node.leads or []][:cfg.max_nodes]
        if not seeds:
            seeds = researcher.plan(node_text(node), cfg.max_nodes, parent={"name": node.name, "kind": node.kind})
        reel_ids = [r for r in session.scalars(select(ReelNode.reel_id).where(ReelNode.node_id == node.id))]
        found = 0

        def linked(_i: int, seed: Seed, child: Node, _check: dict | None) -> None:
            nonlocal found
            if child.id == node_id:
                return
            found += 1
            for rid in reel_ids:
                pos = session.scalar(select(func.coalesce(func.max(ReelNode.position), -1)).where(ReelNode.reel_id == rid)) + 1
                _link(session, rid, child, pos, seed.mention, None, via=node_id)
            session.commit()

        research_seeds(session, seeds, researcher, cfg.sources_per_node, linked)
        node = session.get(Node, node_id)
        node.meta = {**(node.meta or {}), "expanding": False,
                     "expanded_at": datetime.now(timezone.utc).isoformat()}
        session.commit()
        for rid in reel_ids:
            if (r := session.get(Reel, rid)) is not None:
                _reindex(session, r, embedder)
        session.commit()
        return found
    except Exception:
        session.rollback()
        node = session.get(Node, node_id)
        if node is not None:
            node.meta = {**(node.meta or {}), "expanding": False}
            session.commit()
        raise


def research_chunks(reel: Reel) -> list[str]:
    """What a save's nodes add to its search index (app.pipeline.index)."""
    out = []
    for link in sorted(reel_nodes(reel), key=lambda l: l.position):
        n = link.node
        if n.status != "ready":
            continue
        facts = " ".join(f["text"] for f in n.facts or [])
        out.append("\n".join(x for x in (n.name, n.summary, _plain(n.body or ""), facts) if x))
    return out


def reel_nodes(reel: Reel) -> list[ReelNode]:
    from sqlalchemy.orm import object_session

    s = object_session(reel)
    if s is None:
        return []
    return list(s.scalars(select(ReelNode).where(ReelNode.reel_id == reel.id)))


def _plain(md: str) -> str:
    return re.sub(r"\[(\d+)\]", "", re.sub(r"[#*_`>]", "", md))


# ---------- when to run ----------

def auto_research_due(session: Session, reel: Reel) -> bool:
    """Research a newly processed save automatically? (mode auto, under the daily cap, not done already)."""
    cfg = get_settings().research
    if cfg.mode != "auto" or cfg.daily_limit == 0 or research_status(reel):
        return False
    since = datetime.now(timezone.utc) - timedelta(days=1)
    started = session.scalar(select(func.count()).select_from(Reel).where(
        Reel.features["research"]["at"].astext >= since.isoformat())) or 0
    return started < cfg.daily_limit


def queue_item(session: Session, reel: Reel) -> None:
    from app import jobs

    _set_status(reel, "queued")
    jobs.enqueue(session, None, kind=f"research:{reel.id}")


def queue_node(session: Session, node: Node) -> None:
    from app import jobs

    node.meta = {**(node.meta or {}), "expanding": True}
    jobs.enqueue(session, None, kind=f"research_node:{node.id}")
