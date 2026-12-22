from sqlalchemy import select

from app.config import get_settings
from app.models import Creator, Insight, Job, MetricsSnapshot, Reel, Topic
from app.storage import Storage


def _seed(s):
    psy, hist = Topic(name="Psychology"), Topic(name="History")
    c = Creator(handle="some.creator")
    s.add_all([psy, hist, c]); s.flush()
    r1 = Reel(source_key="L1", url="https://www.instagram.com/reel/L1/", status="ready", title="Loss aversion",
              summary="Losses hurt.", creator_id=c.id, tags=["Kahneman"], transcript_original="x",
              features={"hook": "h"})
    r1.topics = [psy]
    r1.insights = [Insight(position=0, text="Losses ~2x gains")]
    r2 = Reel(source_key="L2", url="https://www.instagram.com/reel/L2/", status="failed", error="boom",
              current_step="fetch")
    r2.topics = [hist]
    s.add_all([r1, r2]); s.flush()
    s.add(MetricsSnapshot(reel_id=r1.id, views=10, likes=2, comments=1)); s.flush()
    return r1, r2, psy, hist


def test_list_and_filter(authed, db_session):
    r1, r2, psy, _ = _seed(db_session)
    body = authed.get("/api/reels").json()
    assert body["total"] == 2 and [i["id"] for i in body["items"]] == [r2.id, r1.id]
    card = next(i for i in body["items"] if i["id"] == r1.id)
    assert card["topics"] == [{"id": psy.id, "name": "Psychology"}] and card["creator_handle"] == "some.creator"
    assert authed.get(f"/api/reels?topic_id={psy.id}").json()["total"] == 1
    assert authed.get("/api/reels?status=failed").json()["items"][0]["error"] == "boom"


def test_detail(authed, db_session):
    r1, *_ = _seed(db_session)
    d = authed.get(f"/api/reels/{r1.id}").json()
    assert [i["text"] for i in d["insights"]] == ["Losses ~2x gains"] and d["tags"] == ["Kahneman"]
    assert d["metrics"]["views"] == 10 and d["features"]["hook"] == "h"
    assert authed.get("/api/reels/999999").status_code == 404


def test_patch_topics_tags_note(authed, db_session, owner_id):
    d_user = owner_id
    r1, _, psy, hist = _seed(db_session)
    r = authed.patch(f"/api/reels/{r1.id}", json={"topic_ids": [hist.id], "tags": ["a"], "note": "n"})
    assert r.status_code == 200
    db_session.refresh(r1)
    assert [t.name for t in r1.topics] == ["History"] and r1.tags == ["a"] and r1.note_of(d_user) == "n"
    assert r1.current_step == "index" and r1.status == "queued"  # note change re-indexes


def test_retry(authed, db_session):
    _, r2, *_ = _seed(db_session)
    assert authed.post(f"/api/reels/{r2.id}/retry").json()["status"] == "queued"
    assert db_session.scalar(select(Job).where(Job.reel_id == r2.id)) is not None


def test_retry_failed_skips_what_would_fail_again(authed, db_session, monkeypatch):
    r1, r2, *_ = _seed(db_session)
    gone = Reel(source_key="L3", url="https://x.com/a/status/3", kind="x", status="failed", error_code="gone")
    reddit = Reel(source_key="L4", url="https://reddit.com/4", kind="reddit", status="failed", error_code="reddit_key")
    db_session.add_all([gone, reddit]); db_session.flush()
    monkeypatch.setattr(get_settings(), "reddit_client_id", None)
    assert authed.post("/api/reels/retry-failed").json() == {"queued": 1, "skipped": 2}
    for r in (r1, r2, gone, reddit):
        db_session.refresh(r)
    assert [r.status for r in (r1, r2, gone, reddit)] == ["ready", "queued", "failed", "failed"]
    monkeypatch.setattr(get_settings(), "reddit_client_id", "id")
    monkeypatch.setattr(get_settings(), "reddit_client_secret", "secret")
    assert authed.post("/api/reels/retry-failed").json() == {"queued": 1, "skipped": 1}


def test_thumbnail_address_changes_only_when_processed_again(authed, db_session):
    from datetime import datetime, timedelta, timezone

    r1, *_ = _seed(db_session)
    d = Storage(get_settings().data_dir).reel_dir(r1.id)
    (d / "thumb.jpg").write_bytes(b"jpg")
    r1.thumb_path, r1.processed_at = f"reels/{r1.id}/thumb.jpg", datetime.now(timezone.utc)
    db_session.flush()

    def url():
        return authed.get(f"/api/reels/{r1.id}").json()["thumb_url"]
    first = url()
    assert "immutable" in authed.get(first).headers["cache-control"]
    assert "immutable" not in authed.get(first.split("?")[0]).headers["cache-control"]
    r1.title = "Renamed"  # anything else about the item: same picture, same address
    db_session.flush()
    assert url() == first
    r1.processed_at += timedelta(minutes=5)
    db_session.flush()
    assert url() != first


def test_delete_removes_files(authed, db_session):
    r1, *_ = _seed(db_session)
    d = Storage(get_settings().data_dir).reel_dir(r1.id)
    (d / "video.mp4").write_bytes(b"x")
    assert authed.delete(f"/api/reels/{r1.id}").status_code == 204
    assert db_session.get(Reel, r1.id) is None and not d.exists()


def test_topics_list_rename_merge(authed, db_session):
    r1, r2, psy, hist = _seed(db_session)
    topics = authed.get("/api/topics").json()
    assert {t["name"]: t["count"] for t in topics} == {"Psychology": 1, "History": 1}
    assert authed.patch(f"/api/topics/{psy.id}", json={"name": "History"}).status_code == 409
    assert authed.patch(f"/api/topics/{psy.id}", json={"name": "Mind"}).json()["name"] == "Mind"
    assert authed.post(f"/api/topics/{hist.id}/merge", json={"into_id": psy.id}).status_code == 200
    db_session.expire_all()
    assert db_session.get(Topic, hist.id) is None
    assert [t.name for t in db_session.get(Reel, r2.id).topics] == ["Mind"]


def test_stats(authed, db_session):
    _seed(db_session)
    s = authed.get("/api/stats").json(); s.pop("worker_alive"); s.pop("models")  # models: test_model_warmup.py
    assert s == {"total": 2, "ready": 1, "processing": 0, "failed": 1}


def test_cookies_upload(authed):
    bad = authed.put("/api/settings/cookies", files={"file": ("c.txt", b"hello", "text/plain")})
    assert bad.status_code == 422
    good = "# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tabc\n"
    assert authed.put("/api/settings/cookies", files={"file": ("c.txt", good.encode(), "text/plain")}).status_code == 200
    s = authed.get("/api/settings").json()
    assert s["cookies_uploaded"] is True and s["cookies_updated_at"]
    assert "claude_cli_available" in s


def test_media_requires_auth_and_serves(client, db_session):
    r1, *_ = _seed(db_session)
    st = Storage(get_settings().data_dir)
    (st.reel_dir(r1.id) / "thumb.jpg").write_bytes(b"\xff\xd8jpg")
    r1.thumb_path = st.relative(st.reel_dir(r1.id) / "thumb.jpg"); db_session.flush()
    assert client.get(f"/media/{r1.id}/thumb").status_code == 401
    client.post("/api/login", json={"token": "test-token"})
    assert client.get(f"/media/{r1.id}/thumb").content == b"\xff\xd8jpg"
    assert client.get(f"/media/{r1.id}/video").status_code == 404


def test_reprocess_all(authed, db_session):
    _seed(db_session)
    assert authed.post("/api/reels/reprocess-all").json() == {"queued": 1}


def test_media_serves_item_images(authed, db_session):
    st = Storage(get_settings().data_dir)
    r = Reel(source_key="img:abc", kind="image", status="ready"); db_session.add(r); db_session.flush()
    p = st.reel_dir(r.id) / "upload.png"
    p.write_bytes(b"\x89PNGdata")
    r.images = [st.relative(p)]; db_session.flush()
    res = authed.get(f"/media/{r.id}/image/0")
    assert res.status_code == 200 and res.content == b"\x89PNGdata" and res.headers["content-type"] == "image/png"
    assert authed.get(f"/media/{r.id}/image/5").status_code == 404
    assert authed.get(f"/api/reels/{r.id}").json()["image_urls"] == [f"/media/{r.id}/image/0"]
