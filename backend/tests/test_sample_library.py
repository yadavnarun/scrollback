"""The sample library (app.sample, /api/sample): added into the user's own library next to real items, visibly marked,
and removed again without touching anything real. The embedder is a fake; no model is downloaded."""
from sqlalchemy import func, select

from app import sample
from app.models import Chunk, Collection, Conversation, Digest, Reel, Topic, TopicSynthesis
from tests.fakes import FakeEmbedder


def _real_item(db_session, title="My own save about hooks"):
    from app.models import Insight

    r = Reel(kind="web", source_key="https://example.org/mine", url="https://example.org/mine", title=title,
             summary="Something I saved myself.", status="ready")
    r.insights.append(Insight(position=0, text="A real point.", importance="core", kind="fact"))
    db_session.add(r)
    db_session.flush()
    return r


def _embed_inline(monkeypatch, loaded: bool):
    import app.api.sample as api

    monkeypatch.setattr(api, "embedder_loaded", lambda: loaded)
    monkeypatch.setattr(api, "get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(api, "_in_background", lambda fn: fn())


def test_add_and_remove_leaves_real_items_alone(authed, db_session, monkeypatch, owner_id):
    _embed_inline(monkeypatch, loaded=True)
    mine = _real_item(db_session)
    # one the user already has (the default collections), with the same name as a sample's
    real_collection = db_session.scalar(select(Collection).where(Collection.user_id == owner_id,
                                                                 Collection.name == "Projects"))
    if real_collection is None:
        real_collection = Collection(user_id=owner_id, name="Projects")
        db_session.add(real_collection)
        db_session.flush()

    assert authed.get("/api/sample").json() == {"count": 0}
    r = authed.post("/api/sample")
    assert r.status_code == 200 and r.json() == {"count": len(sample.ITEMS), "indexing": False}
    assert authed.get("/api/sample").json()["count"] == len(sample.ITEMS)
    assert authed.post("/api/sample").status_code == 409  # once

    today = authed.get("/api/today").json()
    assert today["just_understood"] and all(c["sample"] for c in today["just_understood"])
    # the most visual saves first, each with its photo
    assert [c["title"] for c in today["just_understood"]] == [item[3] for item in sample.ITEMS[:sample.JUST_SAVED]]
    assert all(c["title"] in sample.PHOTOS and c["thumb_url"] for c in today["just_understood"])
    assert today["recall"]["due"] > 0
    listed = authed.get("/api/reels").json()
    cards = listed["items"] if isinstance(listed, dict) else listed
    assert {c["id"]: c["sample"] for c in cards}[mine.id] is False
    sid = next(c["id"] for c in cards if c["sample"])
    assert authed.get(f"/api/reels/{sid}").json()["sample"] is True
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))) == 0

    r = authed.delete("/api/sample")
    assert r.status_code == 200 and r.json() == {"removed": len(sample.ITEMS)}
    assert db_session.get(Reel, mine.id) is not None and db_session.get(Reel, mine.id).insights
    assert db_session.get(Collection, real_collection.id) is not None  # theirs, not ours
    assert not db_session.scalar(select(func.count()).select_from(Reel).where(Reel.source_key.startswith("sample:")))
    assert not db_session.scalar(select(func.count()).select_from(Conversation))
    assert not db_session.scalar(select(func.count()).select_from(Collection).where(
        Collection.description == sample.SAMPLE_COLLECTION))
    assert not db_session.scalar(select(func.count()).select_from(TopicSynthesis))
    assert not db_session.scalar(select(func.count()).select_from(Topic).where(Topic.name == "Cooking"))
    assert authed.get("/api/sample").json() == {"count": 0}


def test_an_existing_digest_is_kept(authed, db_session, monkeypatch, owner_vault):
    from app.sample import this_week

    _embed_inline(monkeypatch, loaded=True)
    db_session.add(Digest(vault_id=owner_vault, week_start=this_week(), item_count=1, citations=[], markdown="Mine"))
    db_session.flush()
    authed.post("/api/sample")
    authed.delete("/api/sample")
    assert [d.markdown for d in db_session.scalars(select(Digest))] == ["Mine"]


def test_without_the_model_it_embeds_later(authed, db_session, monkeypatch):
    """Fresh install: the embedding model is still downloading, so the sample is added at once and embedded after."""
    import app.api.sample as api

    calls = []
    monkeypatch.setattr(api, "embedder_loaded", lambda: False)
    monkeypatch.setattr(api, "get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(api, "_in_background", calls.append)
    assert authed.post("/api/sample").json()["indexing"] is True
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))) > 0
    assert len(calls) == 1
    calls[0]()  # the model arrived
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))) == 0


def test_each_user_has_their_own(member, authed, monkeypatch, db_session):
    _embed_inline(monkeypatch, loaded=True)
    _, bob = member("Bob")
    assert authed.post("/api/sample").status_code == 200
    assert bob.post("/api/sample").status_code == 200  # no clash with the owner's copy
    assert bob.get("/api/sample").json()["count"] == len(sample.ITEMS)
    bob.delete("/api/sample")
    assert authed.get("/api/sample").json()["count"] == len(sample.ITEMS)
    assert bob.get("/api/sample").json()["count"] == 0


def test_every_photo_mapping_points_to_a_file():
    titles = {item[3] for item in sample.ITEMS}
    assert sample.PHOTOS and set(sample.PHOTOS) <= titles
    for title, name in sample.PHOTOS.items():
        assert (sample.ASSETS / name).is_file(), f"{title}: missing photo {name}"
    credited = (sample.ASSETS / "CREDITS.md").read_text()
    assert all(f"| {name} |" in credited for name in sample.PHOTOS.values())


def test_the_swipe_file_is_a_linked_craft_cluster():
    from app.sample_content import SWIPE_FILE

    items = {item[3]: item for item in sample.ITEMS}
    assert len(SWIPE_FILE) == 6
    for title in SWIPE_FILE:
        kind, _, topic, _, _, _, portrait, _, points, extra = items[title]
        assert (kind, topic, portrait) == ("instagram", "Video Editing", True)
        craft = extra["craft"]
        assert craft["techniques"] and craft["style_tags"] and craft["how_its_made"] and craft["cuts_per_min"] > 0
        for t in craft["techniques"]:
            assert {"name", "category", "confidence", "start_s", "how_to", "evidence"} <= set(t)
            assert t["start_s"] < extra["_duration_s"]
        assert 3 <= len(points) <= 5 and any(p[3] for p in points)
        assert any(title in (a, b) for a, b, _ in sample.LINKS)
    assert {t for t, _ in sample.COLLECTED["Swipe file"]} >= set(SWIPE_FILE)


def test_points_and_links_are_consistent():
    titles = [item[3] for item in sample.ITEMS]
    assert len(titles) == len(set(titles))
    for a, b, reason in sample.LINKS:
        assert a in titles and b in titles and a != b and reason
    for cited, _ in [*((c, a) for _, c, a in sample.CONVERSATIONS), sample.DIGEST, *sample.SYNTHESES.values()]:
        assert set(cited) <= set(titles)
    for item in sample.ITEMS:
        duration = item[9].get("_duration_s")
        for p in item[8]:
            assert (p[3] is None) == (p[4] is None)  # a question always has its answer
            if p[6] is not None:
                assert duration and 0 <= p[6] < duration


def test_the_podcast_is_long_with_timestamped_points(db_session, owner_id, tmp_path):
    from app.sample_content import PODCAST_TITLE

    sample.add_sample_library(db_session, owner_id, tmp_path, FakeEmbedder())
    pod = db_session.scalar(select(Reel).where(Reel.title == PODCAST_TITLE))
    assert pod.kind == "youtube" and 40 * 60 <= pod.duration_s <= 44 * 60
    times = [i.at_s for i in sorted(pod.insights, key=lambda i: i.position)]
    assert len(times) == 12 and times == sorted(times) and times[0] < 300 and times[-1] > 35 * 60
    assert sum(1 for i in pod.insights if i.question) >= 4
    first_users = db_session.scalar(select(Conversation).where(Conversation.title.ilike("%first users%")))
    cited = {c["title"] for m in first_users.messages for c in (m.citations or [])}
    assert {PODCAST_TITLE, "Our first 100 users came from one Reddit comment"} <= cited


def test_thumbnails_are_cropped_photos_or_generated_art(db_session, owner_id, tmp_path):
    from PIL import Image

    from app.vaults import personal_vault_id

    sample.add_sample_library(db_session, owner_id, tmp_path, FakeEmbedder())
    reels = {r.title: r for r in sample.sample_reels(db_session, personal_vault_id(db_session, owner_id))}
    for title in sample.PHOTOS:
        r = reels[title]
        with Image.open(tmp_path / r.thumb_path) as im:
            assert im.size == ((540, 960) if r.features["thumb_aspect"] == "portrait" else (960, 540))
    fallback = reels["How a mechanical watch keeps time with zero electronics"]  # no photo: gradient art
    assert fallback.thumb_path and (tmp_path / fallback.thumb_path).is_file()
    assert not any(k.startswith("_") for r in reels.values() for k in (r.features or {}))


def test_recall_has_a_lived_in_history(authed, db_session, monkeypatch, owner_id):
    from datetime import datetime, timezone

    from app.models import ReviewCard
    from app.review import _local_midnight, to_fsrs

    _embed_inline(monkeypatch, loaded=True)
    authed.post("/api/sample")
    cards = list(db_session.scalars(select(ReviewCard).where(ReviewCard.user_id == owner_id)))
    reviewed = [c for c in cards if c.reps]
    assert len(reviewed) >= 10
    midnight = _local_midnight()
    days = {c.last_reviewed_at.astimezone(midnight.tzinfo).date() for c in reviewed}
    assert len(days) >= 5  # reviews spread over several mornings
    for c in reviewed:  # consistent FSRS state, all of it in the past (today's batch is untouched)
        assert c.last_reviewed_at < midnight and c.stability > 0 and 1 <= c.difficulty <= 10
        assert c.state == 2 and c.step is None and c.interval_days > 0
        assert c.due_at > c.last_reviewed_at and c.insight.reel.created_at <= c.last_reviewed_at
        to_fsrs(c)
    for c in cards:
        if not c.reps:
            assert c.state == 1 and c.stability is None and c.due_at <= datetime.now(timezone.utc)
    today = authed.get("/api/review/today").json()
    assert today["reviewed_today"] == 0 and len(today["cards"]) == today["daily_limit"]
    assert any(c["reps"] for c in today["cards"])  # an older card comes back, not only brand-new ones
    assert authed.get("/api/today").json()["recall"]["next_due_at"]
    assert authed.post(f"/api/review/{today['cards'][0]['id']}", json={"grade": "good"}).status_code == 200


def test_sample_recall_history_shows_a_streak_and_leaves_with_the_sample(authed, db_session, monkeypatch, owner_id):
    from app.models import Event

    _embed_inline(monkeypatch, loaded=True)
    authed.post("/api/sample")
    s = authed.get("/api/review/today").json()["streak"]
    assert s["days"] >= 3 and s["today"] is False  # mornings up to yesterday: alive, not yet done today
    assert authed.get("/api/today").json()["recall"]["streak"] == s
    card = authed.get("/api/review/today").json()["cards"][0]
    authed.post(f"/api/review/{card['id']}", json={"grade": "good"})
    assert authed.get("/api/review/today").json()["streak"] == {"days": s["days"] + 1, "today": True}

    authed.delete("/api/sample")
    left = db_session.scalars(select(Event).where(Event.user_id == owner_id, Event.kind == "recall_grade")).all()
    assert left and not any((e.data or {}).get("sample") for e in left)  # your own answer today stays
    assert authed.get("/api/review/today").json()["streak"] == {"days": 1, "today": True}
