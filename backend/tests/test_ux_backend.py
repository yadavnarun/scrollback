"""Backend for the UX overhaul: recall, browse, related, search filters, ask scope, error codes."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Creator, Insight, Reel, ReviewCard, Topic
from app.pipeline.index import index_step
from app.pipeline.understand import understand_step
from app.review import schedule
from app.storage import Storage
from tests.fakes import FakeAnalyzer, FakeEmbedder, analysis, insight

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)


# ---------- Recall cards from understanding ----------
def test_core_insights_become_review_cards(db_session, tmp_path):
    r = Reel(source_key="ig:RC1", url="u"); db_session.add(r); db_session.flush()
    a = analysis(insights=[insight("Losses hurt 2x", "core"), insight("Minor detail", "trivia"),
                           insight("Use urgency", "core")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a))
    db_session.flush()
    cards = db_session.scalars(select(ReviewCard).join(Insight).where(Insight.reel_id == r.id)).all()
    assert sorted(c.insight.text for c in cards) == ["Losses hurt 2x", "Use urgency"]
    i0 = r.insights[0]
    assert i0.importance == "core" and i0.question.startswith("What about") and i0.answer


def test_schedule_fsrs():
    from app.review import preview

    c = ReviewCard(interval_days=0, ease=2.5, reps=0, lapses=0)
    p = preview(c, NOW)
    assert p["forgot"] == 1 and p["forgot"] <= p["fuzzy"] <= p["good"]
    schedule(c, "good", NOW)
    assert c.state == 2 and c.stability and c.difficulty and c.reps == 1
    assert c.due_at >= NOW + timedelta(days=1) and c.interval_days >= 1
    first = c.interval_days
    later = NOW + timedelta(days=first)
    schedule(c, "good", later)
    assert c.interval_days > first  # a successful recall stretches the gap
    stable = c.stability
    schedule(c, "forgot", c.due_at)
    assert 1 <= c.interval_days <= 3 and c.lapses == 1 and c.stability < stable and c.reps == 3


def test_sm2_history_seeds_fsrs():
    """Cards reviewed before the FSRS switch (no stability yet) keep roughly their SM-2 rhythm."""
    from app.review import preview, to_fsrs

    c = ReviewCard(interval_days=10, ease=2.5, reps=4, lapses=0, due_at=NOW, last_reviewed_at=NOW - timedelta(days=10))
    f = to_fsrs(c)
    assert f.state == 2 and f.stability == 10 and f.difficulty == 5
    assert 10 <= preview(c, NOW)["good"] <= 60 and preview(c, NOW)["forgot"] == 1


def _card(db, text, due, reel_title="Item"):
    r = Reel(source_key=f"ig:{text}", url="u", status="ready", title=reel_title); db.add(r); db.flush()
    i = Insight(reel_id=r.id, position=0, text=text, importance="core", question=f"Q {text}?", answer=f"A {text}")
    db.add(i); db.flush()
    c = ReviewCard(insight_id=i.id, due_at=due); db.add(c); db.flush()
    return c


def test_review_today_caps_and_orders(authed, db_session):
    for n in range(8):
        _card(db_session, f"c{n}", datetime.now(timezone.utc) - timedelta(days=n))
    _card(db_session, "future", datetime.now(timezone.utc) + timedelta(days=3))
    body = authed.get("/api/review/today").json()
    assert len(body["cards"]) == 5 and body["cards"][0]["question"] == "Q c7?"
    assert "future" not in [c["answer"] for c in body["cards"]]
    assert {"id", "question", "answer", "reel_id", "reel_title", "thumb_url", "kind"} <= set(body["cards"][0])


def test_review_grade(authed, db_session):
    c = _card(db_session, "g1", datetime.now(timezone.utc) - timedelta(hours=1))
    r = authed.post(f"/api/review/{c.id}", json={"grade": "good"})
    assert r.status_code == 200
    db_session.refresh(c)
    assert c.reps == 1 and c.due_at > datetime.now(timezone.utc)
    assert authed.post(f"/api/review/{c.id}", json={"grade": "meh"}).status_code == 422


def test_star_and_unstar_insight(authed, db_session):
    r = Reel(source_key="ig:S1", url="u", status="ready"); db_session.add(r); db_session.flush()
    i = Insight(reel_id=r.id, position=0, text="t", importance="supporting", question="q?", answer="a")
    db_session.add(i); db_session.flush()
    assert authed.post(f"/api/insights/{i.id}/recall", json={"on": True}).json()["in_recall"] is True
    card = db_session.scalar(select(ReviewCard).where(ReviewCard.insight_id == i.id))
    assert card and not card.suspended
    assert authed.post(f"/api/insights/{i.id}/recall", json={"on": False}).json()["in_recall"] is False
    db_session.refresh(card)
    assert card.suspended
    detail = authed.get(f"/api/reels/{r.id}").json()
    assert detail["insights"][0] == {"id": i.id, "text": "t", "importance": "supporting", "in_recall": False, "feedback": None,
                                     "kind": "fact", "try_it": None, "practicing": False, "at_s": None}


# ---------- Browse ----------
def _seed_browse(db):
    c1, c2 = Creator(platform="instagram", handle="natgeo"), Creator(platform="youtube", handle="jawed")
    t = Topic(name="Travel"); db.add_all([c1, c2, t]); db.flush()
    rs = []
    for n, (kind, cr, tags, days) in enumerate([("instagram", c1, ["peru"], 1), ("instagram", c1, ["peru", "andes"], 40),
                                               ("youtube", c2, [], 2), ("web", None, [], 3)]):
        r = Reel(source_key=f"k{n}", url="u", kind=kind, status="ready", creator_id=cr.id if cr else None, tags=tags,
                 title=f"T{n}", created_at=datetime.now(timezone.utc) - timedelta(days=days))
        if n < 2:
            r.topics = [t]
        db.add(r); rs.append(r)
    db.flush()
    return rs, c1, t


def test_items_filters_and_cursor(authed, db_session):
    rs, c1, t = _seed_browse(db_session)
    assert authed.get("/api/reels?kind=instagram").json()["total"] == 2
    assert authed.get(f"/api/reels?creator_id={c1.id}").json()["total"] == 2
    assert authed.get("/api/reels?tag=andes").json()["total"] == 1
    since = (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
    assert authed.get(f"/api/reels?from={since}").json()["total"] == 3
    page1 = authed.get("/api/reels?limit=2").json()
    assert len(page1["items"]) == 2 and page1["next_cursor"]
    page2 = authed.get(f"/api/reels?limit=2&cursor={page1['next_cursor']}").json()
    assert {i["id"] for i in page1["items"]}.isdisjoint({i["id"] for i in page2["items"]})
    assert len(page2["items"]) == 2 and page2["next_cursor"] is None


def test_creators_sources_timeline(authed, db_session):
    _seed_browse(db_session)
    creators = authed.get("/api/creators").json()
    assert creators[0]["handle"] == "natgeo" and creators[0]["count"] == 2 and creators[0]["platform"] == "instagram"
    sources = {s["kind"]: s["count"] for s in authed.get("/api/sources").json()}
    assert sources == {"instagram": 2, "youtube": 1, "web": 1}
    months = authed.get("/api/timeline").json()
    assert sum(m["count"] for m in months) == 4 and len(months) in (1, 2, 3)


def test_resurface_returns_older_ready_item(authed, db_session):
    rs, *_ = _seed_browse(db_session)
    body = authed.get("/api/resurface").json()
    assert body["item"]["id"] == rs[1].id  # only item older than 2 weeks


# ---------- Related ----------
def test_related_items(authed, db_session):
    emb = FakeEmbedder()
    items = []
    for code, summary in [("R1", "loss aversion pricing losses"), ("R2", "loss aversion losses shopkeepers"),
                          ("R3", "chocolate cake recipe baking")]:
        r = Reel(source_key=code, url="u", status="ready", title=code, summary=summary); db_session.add(r); db_session.flush()
        index_step(db_session, r, emb); items.append(r)
    rel = authed.get(f"/api/reels/{items[0].id}/related").json()["items"]
    assert [x["id"] for x in rel][:1] == [items[1].id]
    assert items[0].id not in [x["id"] for x in rel]


# ---------- Search filters + snippets ----------
def test_search_filters_and_snippet(authed, db_session, monkeypatch):
    from app.api import search as search_api

    emb = FakeEmbedder()
    monkeypatch.setattr(search_api, "get_embedder", lambda: emb)
    a = Reel(source_key="A", url="u", status="ready", kind="web", title="Loss aversion", summary="loss aversion",
             body_text="References: doi:10.1111/0022-1082.00367 ISSN 0022-1082. loss aversion 1247-1292")
    a.insights = [Insight(position=0, text="Loss aversion means losses loom larger", importance="core")]
    b = Reel(source_key="B", url="u", status="ready", kind="instagram", title="Loss reel", summary="loss aversion reel")
    db_session.add_all([a, b]); db_session.flush()
    index_step(db_session, a, emb); index_step(db_session, b, emb)
    items = authed.get("/api/search", params={"q": "loss aversion", "kind": "web"}).json()["items"]
    assert [i["id"] for i in items] == [a.id]
    assert "doi:" not in items[0]["snippet"] and items[0]["match"] in ("insight", "summary")


# ---------- Ask scope ----------
def test_ask_scope_limits_sources(db_session):
    from app.ask import AskDeps, ask_events
    from tests.test_ask import FakeAnswerer, FakePlanner

    emb = FakeEmbedder()
    t = Topic(name="Psych"); db_session.add(t); db_session.flush()
    a = Reel(source_key="SA", url="u", status="ready", kind="web", title="loss aversion a", summary="loss aversion")
    a.topics = [t]
    b = Reel(source_key="SB", url="u", status="ready", kind="instagram", title="loss aversion b", summary="loss aversion")
    db_session.add_all([a, b]); db_session.flush()
    index_step(db_session, a, emb); index_step(db_session, b, emb)
    deps = AskDeps(embedder=emb, planner=FakePlanner(), answerer=FakeAnswerer())
    ev = list(ask_events(db_session, deps, None, "loss aversion", scope={"topic_ids": [t.id]}))
    meta = next(d for k, d in ev if k == "meta")
    assert [s["reel_id"] for s in meta["sources"]] == [a.id]
    ev = list(ask_events(db_session, deps, None, "loss aversion", scope={"kinds": ["instagram"]}))
    assert [s["reel_id"] for s in next(d for k, d in ev if k == "meta")["sources"]] == [b.id]


# ---------- Error codes ----------
def test_error_codes(db_session, tmp_path):
    from app.pipeline.fetch import DownloadBlocked, DownloadFailed
    from app.pipeline.steps import process_reel
    from tests.fakes import FakeDownloader, make_deps

    cases = [("instagram", DownloadBlocked("login required"), "ig_login"),
             ("youtube", DownloadBlocked("403"), "blocked"),
             ("reddit", DownloadFailed("Reddit needs a free Reddit app key: ..."), "reddit_key"),
             ("web", DownloadFailed("The page returned HTTP 404."), "gone")]
    for n, (kind, err, code) in enumerate(cases):
        r = Reel(kind=kind, source_key=f"E{n}", url="https://x/y", status="queued", current_step="fetch")
        db_session.add(r); db_session.flush()
        process_reel(db_session, r.id, make_deps(tmp_path, fetchers={kind: FakeDownloader(error=err)}))
        assert (r.status, r.error_code) == ("failed", code), kind


def test_settings_reports_reddit_and_citations_have_kind(authed, db_session, monkeypatch):
    s = authed.get("/api/settings").json()
    assert s["reddit_configured"] is False
    from app.ask import AskDeps, ask_events
    from tests.test_ask import FakeAnswerer, FakePlanner
    emb = FakeEmbedder()
    r = Reel(source_key="CK", url="u", status="ready", kind="youtube", title="kind test", summary="kind test words")
    db_session.add(r); db_session.flush(); index_step(db_session, r, emb)
    ev = list(ask_events(db_session, AskDeps(embedder=emb, planner=FakePlanner(), answerer=FakeAnswerer()), None, "kind test words"))
    assert next(d for k, d in ev if k == "meta")["sources"][0]["kind"] == "youtube"


def test_thumb_aspect_from_measured_thumbnail(db_session, tmp_path):
    from PIL import Image

    from app.pipeline.visual import visual_step
    from tests.fakes import FakeOcr, FakeShotDetector

    st = Storage(tmp_path)
    r = Reel(kind="image", source_key="img:tall", status="queued"); db_session.add(r); db_session.flush()
    p = st.reel_dir(r.id) / "upload.png"
    Image.new("RGB", (1080, 1920), "white").save(p)
    r.images = [st.relative(p)]; db_session.flush()
    visual_step(db_session, r, st, FakeShotDetector(), FakeOcr())
    assert r.features["thumb_aspect"] == "portrait"
    from app.api.schemas import reel_card
    assert reel_card(r)["thumb_aspect"] == "portrait"


def test_temporary_failure_schedules_automatic_retry(db_session, tmp_path):
    from app.models import Job
    from app.pipeline.fetch import TemporaryFailure
    from app.pipeline.steps import process_reel
    from tests.fakes import FakeDownloader, make_deps

    r = Reel(kind="web", source_key="TMP", url="https://x/y", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, fetchers={"web": FakeDownloader(error=TemporaryFailure("HTTP 429"))})
    process_reel(db_session, r.id, deps)
    assert (r.status, r.error_code) == ("failed", "rate_limited") and "automatically" in r.error
    job = db_session.scalar(select(Job).where(Job.reel_id == r.id, Job.status == "pending"))
    assert job is not None and job.run_after > datetime.now(timezone.utc) + timedelta(minutes=5)
    for _ in range(3):
        process_reel(db_session, r.id, deps)
    pending = db_session.scalars(select(Job).where(Job.reel_id == r.id, Job.status == "pending")).all()
    assert r.features["auto_retries"] == 3 and len(pending) == 1  # capped: no 4th automatic retry queued


def test_web_429_is_temporary(tmp_path):
    import httpx

    from app.pipeline.fetch import TemporaryFailure
    from app.pipeline.fetchers import WebFetcher
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(429)))
    with pytest.raises(TemporaryFailure):
        WebFetcher(http).download("https://example.com/a", tmp_path, None)
