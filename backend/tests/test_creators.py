from datetime import datetime, timezone

from sqlalchemy import select

from app.creators import NotSupported, analyse_creator, poll_creator
from app.models import Creator, Job, MetricsSnapshot, Reel
from app.sources import parse_source


def test_parse_creator_profiles():
    assert parse_source("https://www.instagram.com/natgeo/").kind == "creator"
    assert parse_source("https://www.instagram.com/natgeo/").key == "creator:instagram:natgeo"
    assert parse_source("https://www.youtube.com/@NatGeo").key == "creator:youtube:natgeo"
    assert parse_source("https://youtube.com/@NatGeo/shorts").key == "creator:youtube:natgeo"
    assert parse_source("https://www.youtube.com/watch?v=dQw4w9WgXcQ").kind == "youtube"


def test_sharing_a_profile_follows_the_creator(authed, db_session):
    r = authed.post("/api/reels", json={"text": "https://www.youtube.com/@NatGeo"})
    assert r.status_code == 200
    body = r.json()
    assert body["followed_creator"]["handle"] == "natgeo" and body["followed_creator"]["platform"] == "youtube"
    c = db_session.get(Creator, body["followed_creator"]["id"])
    assert c.followed and c.followed_at


class FakeLister:
    def __init__(self, entries): self.entries = entries
    def list_recent(self, creator): return self.entries


def _yt(i, views):
    return {"id": i, "url": f"https://www.youtube.com/watch?v={i}", "title": f"T{i}", "view_count": views,
            "like_count": None, "comment_count": None}


def test_first_poll_sets_baseline_then_new_posts_are_saved(db_session):
    c = Creator(platform="youtube", handle="natgeo", followed=True); db_session.add(c); db_session.flush()
    assert poll_creator(db_session, c, FakeLister([_yt("a1", 10), _yt("a2", 20)])) == []
    new = poll_creator(db_session, c, FakeLister([_yt("a3", 5), _yt("a1", 15), _yt("a2", 25)]))
    assert len(new) == 1
    r = db_session.scalar(select(Reel).where(Reel.source_key == "yt:a3"))
    assert r.source == "creator_poll" and r.creator_id == c.id and r.status == "queued"
    assert db_session.scalar(select(Job).where(Job.reel_id == r.id)) is not None
    assert c.last_polled_at and c.poll_error is None


def test_poll_records_metrics_for_saved_posts(db_session):
    c = Creator(platform="youtube", handle="m", followed=True, seen_ids=["b1"]); db_session.add(c); db_session.flush()
    r = Reel(source_key="yt:b1", url="u", status="ready", creator_id=c.id); db_session.add(r); db_session.flush()
    poll_creator(db_session, c, FakeLister([_yt("b1", 999)]))
    snaps = db_session.scalars(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == r.id)).all()
    assert [s.views for s in snaps] == [999]


def test_unsupported_platform_records_reason(db_session):
    c = Creator(platform="instagram", handle="x", followed=True); db_session.add(c); db_session.flush()

    class IG:
        def list_recent(self, creator): raise NotSupported("Instagram doesn't allow automatic checks")
    assert poll_creator(db_session, c, IG()) == []
    assert "Instagram" in c.poll_error


def test_creator_api_follow_detail_and_analysis(authed, db_session):
    c = Creator(platform="youtube", handle="h"); db_session.add(c); db_session.flush()
    for i, v in enumerate([100, 5000]):
        r = Reel(source_key=f"yt:c{i}", url="u", status="ready", creator_id=c.id, title=f"V{i}", features={"hook": f"h{i}"})
        db_session.add(r); db_session.flush()
        db_session.add(MetricsSnapshot(reel_id=r.id, views=v, likes=v // 10))
    db_session.flush()
    assert authed.post(f"/api/creators/{c.id}/follow", json={"on": True}).json()["followed"] is True
    d = authed.get(f"/api/creators/{c.id}").json()
    assert d["handle"] == "h" and d["count"] == 2 and d["top"][0]["title"] == "V1" and d["top"][0]["views"] == 5000
    # audit: with one or two posts the analysis is an AI call that says "send more posts" — refuse it up front
    assert d["can_analyse"] is False and d["min_posts_to_analyse"] == 3
    r = authed.post(f"/api/creators/{c.id}/analyse")
    assert r.status_code == 422 and "at least 3" in r.json()["detail"]
    db_session.add(Reel(source_key="yt:c2", url="u", status="ready", creator_id=c.id, title="V2")); db_session.flush()
    assert authed.get(f"/api/creators/{c.id}").json()["can_analyse"] is True
    assert authed.post(f"/api/creators/{c.id}/analyse").status_code == 202
    assert db_session.scalar(select(Job).where(Job.kind == f"creator_analysis:{c.id}")) is not None


def test_analyse_creator_stores_markdown(db_session):
    c = Creator(platform="youtube", handle="h2"); db_session.add(c); db_session.flush()
    r = Reel(source_key="yt:z", url="u", status="ready", creator_id=c.id, title="Z", features={"hook": "Wait for it", "format": "skit"})
    db_session.add(r); db_session.flush()
    db_session.add(MetricsSnapshot(reel_id=r.id, views=123)); db_session.flush()

    class Analyst:
        def analyse(self, handle, items):
            assert items[0]["views"] == 123 and items[0]["hook"] == "Wait for it"
            return "- Skits win [1]"
    analyse_creator(db_session, c.id, Analyst())
    assert c.analysis == "- Skits win [1]" and c.analysis_citations[0]["reel_id"] == r.id
