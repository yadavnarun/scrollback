"""Deeper (app.research): seeds → sources → cited nodes, shared across saves, expandable; API visibility."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Chunk, Insight, Node, Reel, ReelNode
from app.research import Gathered, Seed, Source, research_item, research_node, seed_key
from tests.fakes import FakeEmbedder


class FakeResearcher:
    """Plans from a fixed table keyed by the save's title; writes a note per seed; records what it gathered."""

    def __init__(self, plans: dict[str, list[Seed]], keys: dict[str, str] | None = None, empty: set[str] = frozenset()):
        self.plans, self.keys, self.empty = plans, keys or {}, set(empty)
        self.gathered: list[str] = []

    def plan(self, item_text, max_nodes, parent=None):
        if parent:
            return self.plans.get(f"node:{parent['name']}", [])[:max_nodes]
        title = item_text.split("\n", 1)[0].removeprefix("Title: ")
        return self.plans.get(title, [])[:max_nodes]

    def gather(self, seed, n):
        self.gathered.append(seed.name)
        if seed.name in self.empty:
            return Gathered([])
        return Gathered([Source(f"About {seed.name}", f"https://example.org/{seed.name}", f"{seed.name} is a thing.",
                                "example.org")], key=self.keys.get(seed.name))

    def write(self, seed, sources):
        return {"found": True, "name": seed.name, "summary": f"{seed.name} is a thing [1].",
                "body": f"{seed.name} explained [1].", "facts": [{"text": f"{seed.name} fact", "source": 1},
                                                                  {"text": "bad cite", "source": 9}],
                "check": {"verdict": "nuances", "note": "The real number is lower [1]."},
                "leads": [{"name": f"{seed.name} lead", "kind": "concept", "why": "next step"},
                          {"name": "", "kind": "concept", "why": "dropped"}]}


def _reel(db, key, title):
    r = Reel(source_key=key, url="u", status="ready", title=title, summary=f"about {title}")
    db.add(r); db.flush()
    db.add(Insight(reel_id=r.id, position=0, text=f"{title} point", importance="core")); db.flush()
    db.refresh(r)
    return r


PAPER = Seed("Attention Is All You Need", "paper", "The reel says it has 100k citations.", "attention paper", "")


def test_research_item_builds_cited_nodes_and_indexes_them(db_session):
    r = _reel(db_session, "R1", "Transformers in 60s")
    fake = FakeResearcher({"Transformers in 60s": [PAPER, Seed("Ashish Vaswani", "person", "first author")]})
    assert research_item(db_session, r.id, fake, FakeEmbedder()) == 2
    links = db_session.scalars(select(ReelNode).where(ReelNode.reel_id == r.id).order_by(ReelNode.position)).all()
    paper = links[0].node
    assert paper.name == PAPER.name and paper.body and paper.sources[0]["url"].startswith("https://example.org")
    assert paper.facts == [{"text": f"{PAPER.name} fact", "source": 1}, {"text": "bad cite", "source": None}]
    assert paper.leads == [{"name": f"{PAPER.name} lead", "kind": "concept", "why": "next step"}]
    assert links[0].mention == PAPER.mention and links[0].check["verdict"] == "nuances"
    assert r.features["research"]["status"] == "done" and r.features["research"]["count"] == 2
    kinds = set(db_session.scalars(select(Chunk.kind).where(Chunk.reel_id == r.id)))
    assert "research" in kinds  # Search and Ask can now find the save by what the web says about its mentions


def test_saves_that_mention_the_same_thing_share_one_node(db_session):
    a, b = _reel(db_session, "A", "Reel A"), _reel(db_session, "B", "Reel B")
    fake = FakeResearcher({"Reel A": [PAPER], "Reel B": [Seed(PAPER.name, "paper", "B's take", "q", "")]})
    research_item(db_session, a.id, fake)
    research_item(db_session, b.id, fake)
    assert fake.gathered == [PAPER.name]  # the second save reuses the fresh node: no second lookup
    assert db_session.scalar(select(Node.id).where(Node.name == PAPER.name)) is not None
    assert len(db_session.scalars(select(Node)).all()) == 1
    assert {l.reel_id for l in db_session.scalars(select(ReelNode))} == {a.id, b.id}


def test_a_stronger_identity_found_while_gathering_merges_with_the_existing_node(db_session):
    a, b = _reel(db_session, "A2", "Reel A"), _reel(db_session, "B2", "Reel B")
    research_item(db_session, a.id, FakeResearcher({"Reel A": [PAPER]}, keys={PAPER.name: "doi:10.1/x"}))
    # B calls it something else, but gathering finds the same DOI
    research_item(db_session, b.id, FakeResearcher({"Reel B": [Seed("the transformer paper", "paper", "", "q", "")]},
                                                   keys={"the transformer paper": "doi:10.1/x"}))
    nodes = db_session.scalars(select(Node)).all()
    assert [n.key for n in nodes] == ["doi:10.1/x"]
    assert {l.reel_id for l in db_session.scalars(select(ReelNode))} == {a.id, b.id}


def test_stale_nodes_are_researched_again(db_session):
    a = _reel(db_session, "S1", "Reel A")
    fake = FakeResearcher({"Reel A": [PAPER]})
    research_item(db_session, a.id, fake)
    node = db_session.scalar(select(Node))
    node.researched_at = datetime.now(timezone.utc) - timedelta(days=400)
    db_session.flush()
    research_item(db_session, a.id, fake)
    assert fake.gathered == [PAPER.name, PAPER.name]
    assert len(db_session.scalars(select(Node)).all()) == 1


def test_nothing_found_makes_no_node(db_session):
    a = _reel(db_session, "E1", "Reel A")
    assert research_item(db_session, a.id, FakeResearcher({"Reel A": [PAPER]}, empty={PAPER.name})) == 0
    assert db_session.scalars(select(Node)).all() == []
    assert a.features["research"]["status"] == "done"


def test_going_deeper_from_a_node_hangs_its_leads_off_the_same_saves(db_session):
    a = _reel(db_session, "D1", "Reel A")
    fake = FakeResearcher({"Reel A": [PAPER]})
    research_item(db_session, a.id, fake)
    parent = db_session.scalar(select(Node))
    assert research_node(db_session, parent.id, fake) == 1
    child = db_session.scalar(select(Node).where(Node.name == f"{PAPER.name} lead"))
    link = db_session.get(ReelNode, (a.id, child.id))
    assert link.via_node_id == parent.id
    assert parent.meta["expanded_at"] and parent.meta["expanding"] is False


def test_seed_keys():
    assert seed_key(Seed("X", "paper", identifier="https://doi.org/10.1145/3292500.3330701")) == "doi:10.1145/3292500.3330701"
    assert seed_key(Seed("X", "paper", identifier="https://arxiv.org/abs/1706.03762v7")) == "arxiv:1706.03762"
    assert seed_key(Seed("Big O", "concept", identifier="https://en.wikipedia.org/wiki/Big_O_notation")) == "wiki:en:big_o_notation"
    assert seed_key(Seed("Daniel Kahneman!", "person")) == "person:daniel-kahneman"


def test_jobs_round_trip():
    from app.jobs import kind_of, spec_for

    s = spec_for("research:12", None)
    assert (s.task, s.kwargs, s.priority) == ("research_item", {"item_id": 12}, -10)
    assert kind_of(s.task, s.kwargs) == ("research:12", None)
    s = spec_for("research_node:7", None)
    assert kind_of(s.task, s.kwargs) == ("research_node:7", None)


def test_gather_reads_pages_skips_feeds_and_falls_back_to_snippets(monkeypatch):
    from app.pipeline.fetch import DownloadResult
    from app.research import Researcher
    from app.research.search import Hit

    class Search:
        def search(self, q, n):
            return [Hit("IG", "https://www.instagram.com/p/x/", "feed"), Hit("Wiki", "https://en.wikipedia.org/wiki/SINDy", "w"),
                    Hit("Blog", "https://blog.example/post", "a snippet")]

    class Web:
        def download(self, url, dest, cookies):
            if "blog" in url:
                raise RuntimeError("403")
            return DownloadResult(None, title="SINDy", body_text="Sparse identification of nonlinear dynamics.")

    g = Researcher(searcher=Search(), web=Web(), wiki=lambda q: [], studies=lambda q, n: []).gather(Seed("SINDy", "concept", query="SINDy"), 3)
    assert [s.url for s in g.sources] == ["https://en.wikipedia.org/wiki/SINDy", "https://blog.example/post"]
    assert g.sources[1].text == "a snippet" and g.key == "wiki:en:sindy"


def test_thin_web_results_fall_back_to_wikipedia_and_claims_get_studies():
    from app.pipeline.fetch import DownloadResult
    from app.research import Researcher
    from app.research.search import Hit

    class NoSearch:
        def search(self, q, n):
            return []

    class Web:
        def download(self, url, dest, cookies):
            return DownloadResult(None, title="Hemocyanin", body_text="Copper-based oxygen carrier.")

    r = Researcher(searcher=NoSearch(), web=Web(), wiki=lambda q: [Hit("Hemocyanin", "https://en.wikipedia.org/wiki/Hemocyanin")],
                   studies=lambda q, n: [{"title": "Octopus hearts", "url": "https://doi.org/10.1/o", "year": 1987,
                                          "cited_by": 40, "abstract": "The systemic heart stops."}])
    g = r.gather(Seed("Hemocyanin", "concept", query="hemocyanin"), 3)
    assert [s.url for s in g.sources] == ["https://en.wikipedia.org/wiki/Hemocyanin"] and g.key == "wiki:en:hemocyanin"
    g = r.gather(Seed("Octopus hearts stop when swimming", "claim", query="octopus heart swimming"), 3)
    assert g.sources[0].site == "openalex.org" and "systemic heart stops" in g.sources[0].text


def test_openalex_title_must_really_match(monkeypatch):
    import httpx

    from app.research import search

    works = {"results": [{"title": "Something else entirely", "id": "https://openalex.org/W1"},
                         {"title": "Attention Is All You Need", "id": "https://openalex.org/W2", "doi": "https://doi.org/10.5/a",
                          "publication_year": 2017, "cited_by_count": 5, "authorships": [{"author": {"display_name": "A. Vaswani"}}],
                          "abstract_inverted_index": {"Attention": [0], "works": [1]},
                          "primary_location": {"landing_page_url": "https://arxiv.org/abs/1706.03762", "source": {"display_name": "NeurIPS"}}}]}
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=works)))
    w = search.openalex_lookup("attention is all you need", http=http)
    assert w["doi"] == "10.5/a" and w["arxiv"] == "1706.03762" and w["abstract"] == "Attention works"
    assert search.openalex_lookup("a paper nobody wrote", http=http) is None


# ---------- API ----------

def test_deeper_api_visibility_and_queueing(authed, db_session, member):
    from app.models import Job

    r = _reel(db_session, "API1", "Reel A")
    research_item(db_session, r.id, FakeResearcher({"Reel A": [PAPER]}))
    node = db_session.scalar(select(Node))
    detail = authed.get(f"/api/reels/{r.id}").json()
    assert detail["deeper"]["status"] == "done" and detail["deeper"]["nodes"][0]["name"] == PAPER.name
    page = authed.get(f"/api/nodes/{node.id}").json()
    assert page["saves"][0]["id"] == r.id and page["saves"][0]["check"]["verdict"] == "nuances" and page["can_edit"]

    _, other = member("Stranger")
    assert other.get(f"/api/nodes/{node.id}").status_code == 404  # can't see the save → can't see the node
    assert other.post(f"/api/nodes/{node.id}/research").status_code == 404

    assert authed.post(f"/api/nodes/{node.id}/research").json() == {"expanding": True}
    assert authed.post(f"/api/reels/{r.id}/research").json()["status"] == "queued"
    kinds = set(db_session.scalars(select(Job.kind).where(Job.status == "pending")))
    assert {f"research:{r.id}", f"research_node:{node.id}"} <= kinds


def test_backfill_queues_unresearched_saves(authed, db_session):
    done = _reel(db_session, "BF1", "Done")
    research_item(db_session, done.id, FakeResearcher({}))
    todo = _reel(db_session, "BF2", "Todo")
    assert authed.post("/api/research/backfill", json={"limit": 10}).json() == {"queued": 1, "more": False}
    db_session.refresh(todo)
    assert todo.features["research"]["status"] == "queued"


def test_auto_research_respects_mode_and_daily_cap(db_session, monkeypatch):
    from app.config import get_settings
    from app.research import auto_research_due, queue_item

    r1, r2 = _reel(db_session, "AU1", "One"), _reel(db_session, "AU2", "Two")
    cfg = get_settings().research
    monkeypatch.setattr(cfg, "daily_limit", 1)
    assert auto_research_due(db_session, r1)
    queue_item(db_session, r1); db_session.flush()
    assert not auto_research_due(db_session, r1)  # already queued
    assert not auto_research_due(db_session, r2)  # cap reached
    monkeypatch.setattr(cfg, "daily_limit", 5)
    monkeypatch.setattr(cfg, "mode", "manual")
    assert not auto_research_due(db_session, r2)


class ConcurrentResearcher(FakeResearcher):
    """Counts how many seeds are being gathered and written at once."""

    def __init__(self, plans, delay=0.15, fail: set[str] = frozenset()):
        super().__init__(plans)
        import threading

        self.lock, self.now, self.peak, self.delay, self.fail = threading.Lock(), 0, 0, delay, set(fail)
        self.writes = 0

    def _busy(self, fn):
        import time

        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)
        try:
            time.sleep(self.delay)
            return fn()
        finally:
            with self.lock:
                self.now -= 1

    def gather(self, seed, n):
        if seed.name in self.fail:
            raise RuntimeError("search engine down")
        return self._busy(lambda: FakeResearcher.gather(self, seed, n))

    def write(self, seed, sources):
        self.writes += 1
        return self._busy(lambda: FakeResearcher.write(self, seed, sources))


def test_seeds_are_researched_side_by_side_with_bounded_calls(db_session, monkeypatch):
    import time

    from app.config import get_settings

    monkeypatch.setattr(get_settings().research, "concurrency", 3)
    t = [Seed(f"Thing {i}", "concept", f"mention {i}") for i in range(5)]
    r = _reel(db_session, "C1", "Five things")
    # max_nodes (5) seeds: Thing 0 twice (researched once), Thing 3's search fails
    fake = ConcurrentResearcher({"Five things": [t[0], t[4], Seed("Thing 0", "concept", "again"), t[1], t[3], t[2]]},
                                fail={"Thing 3"})
    t0 = time.monotonic()
    assert research_item(db_session, r.id, fake) == 3  # one seed failed; the others still land
    took = time.monotonic() - t0
    assert fake.peak == 3  # research.concurrency at once, never more
    assert fake.writes == 3  # one note (AI call) per thing found; plan + notes = 4 calls for this save
    assert took < 0.8  # serially: 3 gathers + 3 writes at 0.15 s each = 0.9 s
    links = db_session.scalars(select(ReelNode).where(ReelNode.reel_id == r.id).order_by(ReelNode.position)).all()
    assert [l.node.name for l in links] == ["Thing 0", "Thing 4", "Thing 1"]  # the plan's order
    assert r.features["research"]["status"] == "done"


def test_concurrency_one_is_serial(db_session, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings().research, "concurrency", 1)
    r = _reel(db_session, "C2", "Two things")
    fake = ConcurrentResearcher({"Two things": [Seed("A", "concept"), Seed("B", "concept")]}, delay=0.01)
    assert research_item(db_session, r.id, fake) == 2 and fake.peak == 1


def test_notes_are_written_by_the_fast_model_unless_configured(monkeypatch):
    import app.ai
    from app.config import get_settings
    from app.research import Researcher

    seen = []
    monkeypatch.setattr(app.ai, "structured", lambda prompt, schema, **kw: seen.append(kw["task"]) or {})
    src = [Source("About X", "https://example.org/x", "X is a thing.", "example.org")]
    Researcher(searcher=object(), web=object()).write(Seed("X", "concept"), src)
    monkeypatch.setattr(get_settings().research, "writer", "pipeline")
    Researcher(searcher=object(), web=object()).write(Seed("X", "concept"), src)
    assert seen == ["fast", "pipeline"]
    assert get_settings().research.mode == "auto"  # Deeper's default mode is unchanged
