"""Regression tests for the second end-to-end audit (pipeline / flows / lead lists): duplicate-share response,
citations to deleted items, Recall schedule and double taps, unreadable uploads, digests, Ask citations."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Conversation, Digest, Insight, Job, Message, Reel, ReviewCard, Topic, TopicSynthesis

URL = "https://www.instagram.com/reel/AUDIT2/"


def _ready(s, key, topic=None, created_at=None, title="An item", insights=("A real point",)):
    r = Reel(source_key=key, url=f"https://example.com/{key}", kind="web", status="ready", title=title,
             summary="s", created_at=created_at or datetime.now(timezone.utc))
    r.insights = [Insight(position=n, text=t, importance="core") for n, t in enumerate(insights)]
    if topic is not None:
        r.topics = [topic]
    s.add(r); s.flush()
    return r


def _cite(*reels):
    return [{"n": n, "reel_id": r.id, "title": r.title, "creator_handle": None, "thumb_url": None, "kind": r.kind}
            for n, r in enumerate(reels, 1)]


# ---------- sharing something already saved ----------

def test_resharing_a_failed_save_is_reported_as_a_retry(authed, db_session):
    first = authed.post("/api/reels", json={"text": URL}).json()
    reel = db_session.get(Reel, first["id"])
    reel.status, reel.error = "failed", "That website couldn't be found — check the link."
    db_session.flush()
    r = authed.post("/api/reels", json={"text": URL}).json()
    assert {k: r[k] for k in ("id", "status", "duplicate", "previous_status", "retried")} == \
        {"id": first["id"], "status": "queued", "duplicate": True, "previous_status": "failed", "retried": True}


def test_resharing_a_ready_save_is_not_a_retry(authed, db_session):
    first = authed.post("/api/reels", json={"text": URL}).json()
    db_session.get(Reel, first["id"]).status = "ready"; db_session.flush()
    r = authed.post("/api/reels", json={"text": URL}).json()
    assert (r["status"], r["previous_status"], r["retried"], r["duplicate"]) == ("ready", "ready", False, True)
    assert authed.post("/api/reels", json={"text": "https://example.com/brand-new"}).json()["retried"] is False


# ---------- deleting an item that AI writing cites ----------

def test_deleting_a_cited_item_rewrites_the_topic_and_hides_the_dead_citation(authed, db_session, owner_vault):
    t = Topic(name="Audit2 topic"); db_session.add(t); db_session.flush()
    gone, stays = _ready(db_session, "D1", t, title="Gone"), _ready(db_session, "D2", t, title="Stays")
    db_session.add(TopicSynthesis(topic_id=t.id, vault_id=owner_vault, markdown="- A [1] B [2]",
                                  citations=_cite(gone, stays), item_count=2))
    db_session.flush()
    assert authed.delete(f"/api/reels/{gone.id}").status_code == 204
    body = authed.get(f"/api/topics/{t.id}").json()
    assert [c["reel_id"] for c in body["synthesis_citations"]] == [stays.id]  # no citation 404s
    assert db_session.scalar(select(Job).where(Job.kind == f"synthesize_topic:{t.id}@{owner_vault}",
                                               Job.status == "pending"))


def test_deleting_the_last_item_of_a_topic_clears_its_synthesis(authed, db_session, owner_vault):
    t = Topic(name="Audit2 lonely"); db_session.add(t); db_session.flush()
    only = _ready(db_session, "D3", t)
    db_session.add(TopicSynthesis(topic_id=t.id, vault_id=owner_vault, markdown="- Only [1]", citations=_cite(only)))
    db_session.flush()
    authed.delete(f"/api/reels/{only.id}")
    db_session.expire_all()
    assert db_session.get(TopicSynthesis, (t.id, owner_vault)) is None
    assert db_session.scalar(select(Job).where(Job.kind.startswith(f"synthesize_topic:{t.id}"))) is None


def test_deleting_a_cited_item_rebuilds_the_digest_and_filters_it(authed, db_session, owner_vault):
    week = date(2026, 11, 30)
    at = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    gone, stays = _ready(db_session, "D4", created_at=at, title="Gone"), _ready(db_session, "D5", created_at=at)
    db_session.add(Digest(week_start=week, markdown="Big idea [1][2]", item_count=2, citations=_cite(gone, stays)))
    db_session.flush()
    authed.delete(f"/api/reels/{gone.id}")
    d = next(x for x in authed.get("/api/digests").json() if x["week_start"] == week.isoformat())
    assert [c["reel_id"] for c in d["citations"]] == [stays.id]
    assert db_session.scalar(select(Job).where(Job.kind == f"digest:{week.isoformat()}@{owner_vault}",
                                               Job.status == "pending"))


def test_digest_with_nothing_left_is_removed(authed, db_session):
    week = date(2026, 11, 23)
    only = _ready(db_session, "D6", created_at=datetime(2026, 11, 24, 12, tzinfo=timezone.utc))
    db_session.add(Digest(week_start=week, markdown="Idea [1]", item_count=1, citations=_cite(only)))
    db_session.flush()
    authed.delete(f"/api/reels/{only.id}")
    assert db_session.scalar(select(Digest).where(Digest.week_start == week)) is None


def test_ask_history_hides_citations_to_deleted_items(authed, db_session):
    gone, stays = _ready(db_session, "D7", title="Gone"), _ready(db_session, "D8", title="Stays")
    c = Conversation(title="q"); db_session.add(c); db_session.flush()
    db_session.add(Message(conversation_id=c.id, role="assistant", content="A [1] B [2]", citations=_cite(gone, stays)))
    db_session.flush()
    authed.delete(f"/api/reels/{gone.id}")
    msg = authed.get(f"/api/conversations/{c.id}").json()["messages"][0]
    assert [x["reel_id"] for x in msg["citations"]] == [stays.id]


# ---------- digests ----------

def test_digest_rebuild_updates_its_timestamp_and_skips_empty_items(db_session, monkeypatch):
    from app.config import get_settings
    from app.digest import build_digest

    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    week = date(2026, 11, 16)
    at = datetime(2026, 11, 17, 9, tzinfo=timezone.utc)
    real = _ready(db_session, "G1", created_at=at, title="Real")
    _ready(db_session, "G2", created_at=at, title="Blank red image", insights=())  # nothing to say
    old = datetime(2026, 11, 18, tzinfo=timezone.utc)
    db_session.add(Digest(week_start=week, markdown="old", item_count=9, created_at=old)); db_session.flush()

    class Synth:
        def synthesize(self, label, sources):
            self.sources = sources
            return "new [1]"
    synth = Synth()
    d = build_digest(db_session, week, synth)
    assert [s.reel_id for s in synth.sources] == [real.id] and d.item_count == 1
    assert d.created_at > old + timedelta(days=1)  # "Run now" shows when it was refreshed


# ---------- Recall ----------

def _card(s, key, due, reviewed=None):
    r = _ready(s, key)
    i = r.insights[0]
    i.question, i.answer = "Q?", "A"
    i.cards = [ReviewCard(due_at=due, last_reviewed_at=reviewed, state=1, step=0)]
    s.flush()
    return i.cards[0]


def test_next_due_is_never_in_the_past_when_the_daily_limit_is_hit(authed, db_session):
    past = datetime.now(timezone.utc) - timedelta(hours=5)
    for n in range(4):
        _card(db_session, f"R{n}", past)
    body = authed.get("/api/review/today?limit=2").json()
    assert len(body["cards"]) == 2
    nxt = datetime.fromisoformat(body["next_due_at"])
    assert nxt > datetime.now(timezone.utc)  # the leftover cards wait for tomorrow's batch


def test_next_due_keeps_a_future_date(authed, db_session):
    later = datetime.now(timezone.utc) + timedelta(days=3)
    _card(db_session, "R9", later)
    body = authed.get("/api/review/today").json()
    assert body["cards"] == [] and datetime.fromisoformat(body["next_due_at"]) == later


def test_double_tapped_grade_counts_once(authed, db_session):
    card = _card(db_session, "R10", datetime.now(timezone.utc) - timedelta(hours=1))
    first = authed.post(f"/api/review/{card.id}", json={"grade": "good"}).json()
    again = authed.post(f"/api/review/{card.id}", json={"grade": "good"}).json()
    db_session.refresh(card)
    assert card.reps == 1 and first["duplicate"] is False and again["duplicate"] is True
    assert again["due_at"] == first["due_at"]


def test_quick_regrade_with_a_different_grade_replaces_the_first(authed, db_session):
    """Undo in Recall, then a different grade: the second grade replaces the first (one review, not two)."""
    card = _card(db_session, "R11", datetime.now(timezone.utc) - timedelta(hours=1))
    good = authed.post(f"/api/review/{card.id}", json={"grade": "good"}).json()
    forgot = authed.post(f"/api/review/{card.id}", json={"grade": "forgot"}).json()
    db_session.refresh(card)
    assert forgot["duplicate"] is False and card.reps == 1
    assert datetime.fromisoformat(forgot["due_at"]) < datetime.fromisoformat(good["due_at"])


# ---------- pipeline ----------

def test_upload_that_is_not_an_image_fails_plainly_instead_of_making_junk(db_session, tmp_path):
    from app.pipeline.steps import process_reel
    from tests.fakes import make_deps

    deps = make_deps(tmp_path)
    r = Reel(kind="image", source_key="img:junk", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    bogus = deps.storage.reel_dir(r.id) / "upload.png"
    bogus.write_bytes(b"\x00\x00\x00 ftypisom not really a png")
    r.images = [deps.storage.relative(bogus)]; db_session.flush()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert (r.status, r.current_step, r.error_code) == ("failed", "visual", "unreadable")
    assert r.error.startswith("Couldn't open this image")
    assert deps.analyzer.calls == 0  # no AI call spent on it


def test_item_without_insights_is_not_linked(db_session, tmp_path):
    from app.pipeline.steps import process_reel
    from tests.fakes import FakeAnalyzer, analysis, make_deps

    class Linker:
        calls = 0

        def explain(self, item, neighbours):
            Linker.calls += 1
            return {}
    deps = make_deps(tmp_path, analyzer=FakeAnalyzer(analysis(insights=[])))
    deps.linker = Linker()
    r = Reel(source_key="NL1", url="https://www.instagram.com/reel/NL1/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, deps)
    assert r.status == "ready" and not r.insights and Linker.calls == 0


# ---------- Ask ----------

def test_ask_keeps_only_the_sources_the_answer_cites(db_session):
    from app.ask import AskDeps, ask_events, cited_numbers
    from app.pipeline.index import index_step
    from tests.fakes import FakeEmbedder

    class Planner:
        def plan(self, q, h): return []

    class Answerer:
        def stream_answer(self, q, h, sources):
            yield f"Only one is about hooks [{len(sources)}]."

    emb = FakeEmbedder()
    for k in ("A1", "A2"):
        r = _ready(db_session, k, title=f"hooks item {k}")
        index_step(db_session, r, emb)
    ev = list(ask_events(db_session, AskDeps(embedder=emb, planner=Planner(), answerer=Answerer()), None, "hooks"))
    meta = next(d for k, d in ev if k == "meta")
    done = ev[-1]
    assert done[0] == "done" and len(meta["sources"]) == 2 and done[1]["cited"] == [2]
    assert [c["n"] for c in db_session.get(Message, done[1]["message_id"]).citations] == [2]
    assert next(d for k, d in ev if k == "status")["message"] == "Searching your library…"
    assert cited_numbers("a [1][3] b [2, 4] c [x]") == {1, 2, 3, 4}
