from sqlalchemy import select

from app.models import Collection, Reel, ReelCollection
from app.pipeline.understand import build_prompt, understand_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis


def _reel(s, key="C", **kw):
    r = Reel(source_key=key, url="u", status="ready", **({"title": key} | kw))
    s.add(r); s.flush()
    return r


def test_crud_and_counts(authed, db_session):
    c = authed.post("/api/collections", json={"name": "  Woodwork  "}).json()
    assert c["name"] == "Woodwork"
    assert authed.post("/api/collections", json={"name": "Woodwork"}).status_code == 409
    assert authed.post("/api/collections", json={"name": " "}).status_code == 422
    assert authed.patch(f"/api/collections/{c['id']}", json={"name": "Build it"}).json()["name"] == "Build it"
    r = _reel(db_session); db_session.commit()
    out = authed.put(f"/api/reels/{r.id}/collections", json={"ids": [c["id"], 9999]}).json()
    assert out["collections"] == [{"id": c["id"], "name": "Build it", "source": "user"}]
    assert {x["id"]: x["count"] for x in authed.get("/api/collections").json()}[c["id"]] == 1
    assert [i["id"] for i in authed.get("/api/reels", params={"collection_id": c["id"]}).json()["items"]] == [r.id]
    assert authed.get(f"/api/reels/{r.id}").json()["collections"][0]["name"] == "Build it"
    assert authed.delete(f"/api/collections/{c['id']}").status_code == 204
    assert authed.get(f"/api/reels/{r.id}").status_code == 200   # the item stays


def test_ai_suggests_collections_but_never_overrides_the_owner(db_session, tmp_path):
    db_session.execute(Collection.__table__.delete())   # start from just these two
    diy = Collection(name="DIY", description="make things"); learn = Collection(name="Learn")
    db_session.add_all([diy, learn]); db_session.flush()
    old = _reel(db_session, "OLD", title="Fix a leaking tap")
    db_session.add(ReelCollection(reel_id=old.id, collection_id=diy.id, source="user")); db_session.flush()

    r = _reel(db_session, "NEW")
    fa = FakeAnalyzer(analysis(collections=["diy", "Nope", "Learn", "DIY"]))
    understand_step(db_session, r, Storage(tmp_path), fa)
    links = {(l.collection.name, l.source) for l in db_session.scalars(select(ReelCollection).where(ReelCollection.reel_id == r.id))}
    assert links == {("DIY", "ai"), ("Learn", "ai")}
    sent = {c["name"]: c for c in fa.last_kwargs["collections"]}
    assert sent["DIY"]["examples"] == ["Fix a leaking tap"] and sent["DIY"]["description"] == "make things"

    # the owner decides: only Learn. Reprocessing must not bring DIY back.
    db_session.execute(ReelCollection.__table__.delete().where(ReelCollection.reel_id == r.id))
    db_session.add(ReelCollection(reel_id=r.id, collection_id=learn.id, source="user"))
    r.features = {**(r.features or {}), "collections_set": True}; db_session.flush()
    understand_step(db_session, r, Storage(tmp_path), fa)
    links = {(l.collection.name, l.source) for l in db_session.scalars(select(ReelCollection).where(ReelCollection.reel_id == r.id))}
    assert links == {("Learn", "user")}


def test_prompt_lists_collections_with_examples():
    p = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[], collections=[{"name": "DIY", "description": "make things", "examples": ["Fix a tap"]}])
    assert '- DIY — make things (already filed: "Fix a tap")' in p


def test_trusted_collections_are_auto_filed_and_counted(db_session, tmp_path, authed):
    from app.models import Event
    db_session.execute(Collection.__table__.delete())
    diy = Collection(name="DIY"); db_session.add(diy); db_session.flush()
    for _ in range(5):
        db_session.add(Event(kind="collections_set", data={"accepted": ["DIY"], "dropped": []}))
    db_session.add(Event(kind="collections_set", data={"accepted": [], "dropped": ["DIY"]}))  # 5/6 = 83% kept
    r = _reel(db_session, "AUTO"); db_session.commit()
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(analysis(collections=["DIY"])))
    db_session.commit()
    assert [(l.collection.name, l.source) for l in r.collection_links] == [("DIY", "auto")]
    assert authed.get("/api/collections").json()[0]["count"] == 1
    assert [i["id"] for i in authed.get("/api/reels", params={"collection_id": diy.id}).json()["items"]] == [r.id]


def test_untrusted_collection_stays_a_suggestion():
    from app.pipeline.understand import trusted
    assert not trusted(None) and not trusted((4, 0)) and not trusted((5, 2)) and trusted((8, 1))


def test_topic_corrections_reach_the_prompt(db_session, tmp_path):
    from app.models import Event
    from app.pipeline.understand import topic_corrections
    r = _reel(db_session, "FIX", title="Ashby job board trick")
    db_session.add(Event(kind="topics_changed", reel_id=r.id, data={"from": ["Startups"], "to": ["Careers"]})); db_session.flush()
    assert topic_corrections(db_session) == ['"Ashby job board trick": Startups → Careers']
    fa = FakeAnalyzer()
    understand_step(db_session, _reel(db_session, "NEXT"), Storage(tmp_path), fa)
    assert fa.last_kwargs["corrections"] == ['"Ashby job board trick": Startups → Careers']
    p = build_prompt(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[], corrections=['"X": A → B'])
    assert 'follow the same judgement:\n- "X": A → B' in p
