from app.models import Creator, Reel


def test_item_detail_includes_creator_id(authed, db_session):
    c = Creator(platform="instagram", handle="itempage"); db_session.add(c); db_session.flush()
    r = Reel(source_key="ip:1", url="u", status="ready", creator_id=c.id, title="T"); db_session.add(r)
    bare = Reel(source_key="ip:2", url="u", status="ready", title="B"); db_session.add(bare)
    db_session.flush()
    d = authed.get(f"/api/reels/{r.id}").json()
    assert d["creator_id"] == c.id and d["creator_handle"] == "itempage"
    assert authed.get(f"/api/reels/{bare.id}").json()["creator_id"] is None


def test_patch_keeps_creator_id(authed, db_session):
    c = Creator(platform="youtube", handle="itempage2"); db_session.add(c); db_session.flush()
    r = Reel(source_key="ip:3", url="u", status="ready", creator_id=c.id, title="T"); db_session.add(r); db_session.flush()
    assert authed.patch(f"/api/reels/{r.id}", json={"tags": ["a"]}).json()["creator_id"] == c.id


def test_delete_topic_keeps_items(authed, db_session):
    from app.models import Topic
    t = Topic(name="Item Page Doomed"); db_session.add(t); db_session.flush()
    r = Reel(source_key="ip:4", url="u", status="ready", title="T", topics=[t]); db_session.add(r); db_session.flush()
    tid, rid = t.id, r.id
    assert authed.delete(f"/api/topics/{tid}").status_code == 204
    db_session.expire_all()
    assert db_session.get(Topic, tid) is None
    assert authed.get(f"/api/reels/{rid}").json()["topics"] == []
    assert authed.delete(f"/api/topics/{tid}").status_code == 404
