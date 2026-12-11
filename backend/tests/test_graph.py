"""Knowledge graph: themes (clustering), tag tidy-up, typed connections, the graph/themes API, Obsidian folder sync,
and graph-aware Ask."""
from types import SimpleNamespace

from sqlalchemy import select

from app.models import Insight, Node, Reel, ReelLink, ReelNode, TagAlias, Theme
from tests.fakes import FakeEmbedder


def _reel(db, key, title, tags=(), entities=()):
    r = Reel(source_key=key, url="u", status="ready", title=title, summary=f"about {title}", tags=list(tags),
             features={"entities": list(entities)})
    db.add(r); db.flush()
    db.add(Insight(reel_id=r.id, position=0, text=f"{title} point", importance="core")); db.flush()
    db.refresh(r)
    return r


def _node(db, name, kind="concept", key=None):
    n = Node(key=key or f"{kind}:{name.lower()}", kind=kind, name=name, summary=f"{name} in short.",
             body=f"{name} explained [1].", facts=[{"text": f"{name} fact", "source": 1}],
             sources=[{"n": 1, "title": f"About {name}", "url": "https://example.org"}], status="ready")
    db.add(n); db.flush()
    return n


def _two_groups(db):
    """Two clearly separate groups of saves, tied together inside by shared tags and names."""
    a = [_reel(db, f"A{i}", f"Sleep tip {i}", tags=["sleep", "health"], entities=["Matthew Walker"]) for i in range(4)]
    b = [_reel(db, f"B{i}", f"Postgres trick {i}", tags=["postgres", "databases"], entities=["PostgreSQL"]) for i in range(4)]
    return a, b


class FakeNamer:
    def __init__(self):
        self.calls = []

    def name(self, clusters):
        self.calls.append(clusters)
        return [{"n": c["n"], "name": f"Theme of {c['tags'][0]}", "description": "d"} for c in clusters]


# ---------- themes ----------

def test_themes_cluster_separate_groups_and_keep_names_on_rebuild(db_session, owner_id):
    from app.themes import rebuild_themes

    a, b = _two_groups(db_session)
    namer = FakeNamer()
    assert rebuild_themes(db_session, owner_id, namer) == 2
    themes = db_session.scalars(select(Theme).where(Theme.user_id == owner_id)).all()
    members = sorted(sorted(r.id for r in t.reels) for t in themes)
    assert members == sorted([sorted(r.id for r in a), sorted(r.id for r in b)])
    assert {t.name for t in themes} == {"Theme of sleep", "Theme of postgres"}

    # one more save in the sleep group: members mostly unchanged, so names carry over and the namer isn't asked
    _reel(db_session, "A9", "Sleep tip 9", tags=["sleep", "health"], entities=["Matthew Walker"])
    namer2 = FakeNamer()
    rebuild_themes(db_session, owner_id, namer2)
    assert namer2.calls == []
    assert {t.name for t in db_session.scalars(select(Theme).where(Theme.user_id == owner_id))} == {"Theme of sleep", "Theme of postgres"}


def test_themes_fall_back_to_tags_when_naming_fails(db_session, owner_id):
    from app.themes import rebuild_themes

    _two_groups(db_session)

    class Broken:
        def name(self, clusters):
            raise RuntimeError("model down")

    rebuild_themes(db_session, owner_id, Broken())
    names = {t.name for t in db_session.scalars(select(Theme).where(Theme.user_id == owner_id))}
    assert names == {"Sleep & health", "Postgres & databases"}


def test_explicit_links_pull_saves_together(db_session):
    from app.themes import library_graph

    x, y, z = (_reel(db_session, k, k) for k in ("X", "Y", "Z"))
    db_session.add(ReelLink(reel_id=x.id, other_id=y.id, reason="same idea", kind="same_idea")); db_session.flush()
    g = library_graph(db_session, [x, y, z])
    assert g[x.id][y.id]["weight"] == 1.0 and not g.has_edge(x.id, z.id)


def test_themes_job_round_trip():
    from app import jobs

    spec = jobs.spec_for("build_themes@3", None)
    assert spec.task == "build_themes" and spec.kwargs == {"user_id": 3}
    assert jobs.kind_of(spec.task, spec.kwargs)[0] == "build_themes@3"


# ---------- tag tidy-up ----------

class FakeMerger:
    def __init__(self, merges):
        self.merges_ = merges
        self.seen = []

    def merges(self, groups):
        self.seen.append(groups)
        return self.merges_


def test_tidy_tags_merges_confirmed_near_duplicates(db_session):
    from app.tag_tidy import apply_aliases, tidy_tags

    r1 = _reel(db_session, "T1", "one", tags=["machine learning", "ml"])
    r2 = _reel(db_session, "T2", "two", tags=["Machine-Learning", "cooking"])
    merger = FakeMerger([{"canonical": "machine learning", "aliases": ["Machine-Learning", "made-up"]},
                         {"canonical": "not offered", "aliases": ["cooking"]}])
    assert tidy_tags(db_session, FakeEmbedder(), merger) == 1
    assert {x["tag"] for g in merger.seen[0] for x in g} >= {"machine learning", "Machine-Learning"}  # same spelling key
    db_session.refresh(r2)
    assert r2.tags == ["machine learning", "cooking"]
    assert r1.tags == ["machine learning", "ml"]  # "ml" was never offered as a group member, so stays
    assert db_session.get(TagAlias, "Machine-Learning").canonical == "machine learning"
    assert apply_aliases(db_session, ["Machine-Learning", "machine learning", "x"]) == ["machine learning", "x"]


# ---------- typed connections ----------

def test_link_kind_reads_old_reasons():
    from app.connect import link_kind

    assert link_kind(SimpleNamespace(kind="builds_on", reason="")) == "builds_on"
    assert link_kind(SimpleNamespace(kind=None, reason="Both make the same point about sleep")) != "builds_on"
    assert link_kind(SimpleNamespace(kind="bogus", reason="")) == "related"


def test_related_unions_links_both_ways_and_shared_research(authed, db_session):
    a, b, c = (_reel(db_session, k, f"Save {k}") for k in ("RA", "RB", "RC"))
    db_session.add(ReelLink(reel_id=b.id, other_id=a.id, reason="B builds on A", kind="builds_on"))
    n = _node(db_session, "LSM tree")
    db_session.add_all([ReelNode(reel_id=a.id, node_id=n.id, position=0), ReelNode(reel_id=c.id, node_id=n.id, position=0)])
    db_session.flush()
    items = authed.get(f"/api/reels/{a.id}/related").json()["items"]
    by_id = {i["id"]: i for i in items}
    assert by_id[b.id]["link_kind"] == "builds_on" and by_id[b.id]["link_reason"] == "B builds on A"
    assert "LSM tree" in by_id[c.id]["link_reason"]


# ---------- graph API ----------

def test_graph_has_saves_research_and_shared_names(authed, db_session):
    a, b = _reel(db_session, "GA", "A", entities=["Redis"]), _reel(db_session, "GB", "B", entities=["Redis", "Kafka"])
    n = _node(db_session, "Raft", kind="concept")
    db_session.add(ReelNode(reel_id=a.id, node_id=n.id, position=0, check={"verdict": "supports", "note": ""}))
    db_session.add(ReelLink(reel_id=a.id, other_id=b.id, reason="same idea", kind="same_idea")); db_session.flush()
    g = authed.get("/api/graph").json()
    ids = {x["id"] for x in g["nodes"]}
    assert {f"r{a.id}", f"r{b.id}", f"n{n.id}", "e:redis"} <= ids and "e:kafka" not in ids  # a name on one save isn't a hub
    kinds = {(e["source"], e["target"]): e for e in g["edges"]}
    assert kinds[(f"r{a.id}", f"r{b.id}")]["kind"] == "same_idea"
    assert kinds[(f"r{a.id}", f"n{n.id}")]["verdict"] == "supports"

    local = authed.get(f"/api/graph?focus=node:{n.id}").json()
    assert {x["id"] for x in local["nodes"]} == {f"n{n.id}", f"r{a.id}"}
    assert authed.get("/api/graph?focus=reel:999999").status_code == 404


def test_graph_and_themes_only_show_what_the_user_can_see(authed, db_session, member):
    a = _reel(db_session, "VA", "Owner only")
    n = _node(db_session, "Secret thing")
    db_session.add(ReelNode(reel_id=a.id, node_id=n.id, position=0)); db_session.flush()
    _, other = member()
    g = other.get("/api/graph").json()
    assert all(x["id"] not in (f"r{a.id}", f"n{n.id}") for x in g["nodes"])
    assert other.get(f"/api/graph?focus=reel:{a.id}").status_code == 404
    assert other.get("/api/themes").json()["themes"] == []


def test_themes_api_lists_themes_with_items(authed, db_session, owner_id):
    from app.themes import rebuild_themes

    _two_groups(db_session)
    rebuild_themes(db_session, owner_id, FakeNamer())
    data = authed.get("/api/themes").json()
    assert {t["name"] for t in data["themes"]} == {"Theme of sleep", "Theme of postgres"}
    t = data["themes"][0]
    assert t["count"] == 4 and t["items"]
    one = authed.get(f"/api/themes/{t['id']}").json()
    assert len(one["items"]) == 4
    assert authed.post("/api/themes/rebuild").json() == {"queued": True}


# ---------- Obsidian ----------

def test_obsidian_vault_links_saves_research_and_themes(db_session, owner_id, owner_vault):
    from app.obsidian import build_vault
    from app.themes import rebuild_themes

    a, _ = _two_groups(db_session)
    n = _node(db_session, "Circadian rhythm")
    db_session.add(ReelNode(reel_id=a[0].id, node_id=n.id, position=0, check={"verdict": "nuances", "note": "less"}))
    db_session.flush()
    rebuild_themes(db_session, owner_id, FakeNamer())
    reels = list(db_session.scalars(select(Reel)))
    v = build_vault(db_session, owner_id, reels, owner_vault)
    item = next(body for k, body in v.notes.items() if k.startswith("Items/") and "Sleep tip 0" in k)
    assert "[[Circadian rhythm]]" in item and "[[Theme of sleep]]" in item
    deeper = v.notes["Deeper/Circadian rhythm.md"]
    assert "Sleep tip 0" in deeper and "https://example.org" in deeper
    assert any(k.startswith("Themes/") for k in v.notes)


def test_sync_folder_never_overwrites_or_deletes_your_edits(tmp_path):
    from app.obsidian import Vault, sync_folder

    (tmp_path / "Mine.md").write_text("my own note")
    v = Vault(notes={"A.md": "a1", "B.md": "b1", "Mine.md": "theirs"}, files={})
    assert sync_folder(v, tmp_path)["written"] == 2
    assert (tmp_path / "Mine.md").read_text() == "my own note"

    (tmp_path / "A.md").write_text("I edited this")
    v2 = Vault(notes={"A.md": "a2", "C.md": "c1"}, files={})  # B is gone from the library
    res = sync_folder(v2, tmp_path)
    assert (tmp_path / "A.md").read_text() == "I edited this"
    assert not (tmp_path / "B.md").exists() and (tmp_path / "C.md").read_text() == "c1"
    assert res["removed"] == 1 and (tmp_path / "Mine.md").exists()

    (tmp_path / "C.md").write_text("edited too")
    sync_folder(Vault(notes={}, files={}), tmp_path)
    assert (tmp_path / "C.md").exists() and (tmp_path / "A.md").exists()  # edited files are never deleted


# ---------- graph-aware Ask ----------

def test_ask_adds_research_notes_and_connected_saves(db_session):
    from app.ask import gather_sources
    from app.pipeline.index import index_step as index_reel
    from app.search import Filters

    emb = FakeEmbedder()
    a = _reel(db_session, "QA", "Why sleep matters")
    hidden = _reel(db_session, "QB", "Bedroom temperature")
    other = _reel(db_session, "QC", "Kafka partitions")
    for r in (a, hidden, other):
        index_reel(db_session, r, emb)
    db_session.add(ReelLink(reel_id=a.id, other_id=hidden.id, reason="same subject", kind="same_subject"))
    n = _node(db_session, "Sleep pressure adenosine")
    db_session.add(ReelNode(reel_id=a.id, node_id=n.id, position=0)); db_session.flush()

    plain = gather_sources(db_session, emb, ["why sleep matters"], Filters(), expand=False)
    deep = gather_sources(db_session, emb, ["why sleep matters"], Filters())
    extra = deep[len(plain):]
    assert [s.n for s in deep] == list(range(1, len(deep) + 1))
    research = [s for s in extra if s.node_id == n.id]
    assert research and research[0].reel_id == a.id and "Sleep pressure adenosine fact" in research[0].text
    if hidden.id not in {s.reel_id for s in plain}:
        assert any(s.role == "connected" and s.reel_id == hidden.id for s in extra)
