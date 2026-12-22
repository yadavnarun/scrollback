"""Members and shared vaults: the visibility rule on every read path (one IDOR test per router), vault roles on
writes, sharing into vaults, per-user Recall/notes, and vault-scoped Ask / syntheses / digests.

World (the `world` fixture):
- owner (instance owner, signed in with APP_TOKEN = `authed`) and bob (a member, PAT = `bob`);
- "Team" — a shared vault, owner is owner, bob is editor; carol (`carol`) is a viewer;
- P: in the owner's personal vault only ("zanzibar"), B: in bob's personal vault only ("quokka"),
  S: in Team ("teamwork").
"""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.models import (Collection, Conversation, Creator, Digest, Event, Insight, Job, Message, Practice, Reel,
                        ReviewCard, Topic, Vault, VaultItem, VaultMember)
from app.vaults import resolve_scope, visible_reels
from tests.fakes import FakeEmbedder


def _reel(db, key, vaults, added_by, words, **kw):
    r = Reel(source_key=key, url=f"https://example.com/{key}", kind="web", status="ready", title=f"{words} title",
             summary=f"all about {words}", tags=[f"tag-{words}"], **kw)
    r.insights = [Insight(position=0, text=f"{words} is the core point", importance="core", question="Q?", answer="A")]
    r.vault_items = [VaultItem(vault_id=v, added_by=added_by) for v in vaults]
    db.add(r)
    db.flush()
    return r


@pytest.fixture
def world(db_session, authed, member, owner_id, owner_vault, tmp_path):
    from app.pipeline.index import index_step
    from app.vaults import personal_vault_id

    bob_user, bob = member("Bob")
    carol_user, carol = member("Carol")
    team = Vault(name="Team", kind="shared", context="We are building a pricing page for a SaaS.", created_by=owner_id)
    db_session.add(team); db_session.flush()
    db_session.add_all([VaultMember(vault_id=team.id, user_id=owner_id, role="owner"),
                        VaultMember(vault_id=team.id, user_id=bob_user.id, role="editor"),
                        VaultMember(vault_id=team.id, user_id=carol_user.id, role="viewer")])
    topic = Topic(name="Secret shelf"); db_session.add(topic); db_session.flush()
    creator = Creator(platform="web", handle="privatecreator"); db_session.add(creator); db_session.flush()
    p = _reel(db_session, "P", [owner_vault], owner_id, "zanzibar", creator_id=creator.id,
              features={"craft": {"style_tags": ["secret-cut"]}})
    p.topics = [topic]
    b = _reel(db_session, "B", [personal_vault_id(db_session, bob_user.id)], bob_user.id, "quokka")
    s = _reel(db_session, "S", [team.id], owner_id, "teamwork")
    emb = FakeEmbedder()
    for r in (p, b, s):
        index_step(db_session, r, emb)
    db_session.flush()

    class W:
        pass
    w = W()
    w.owner_id, w.owner_vault, w.team, w.topic, w.creator = owner_id, owner_vault, team, topic, creator
    w.bob_user, w.bob, w.carol_user, w.carol, w.owner = bob_user, bob, carol_user, carol, authed
    w.p, w.b, w.s, w.emb = p, b, s, emb
    return w


# ---------- the helper ----------

def test_visible_reels_follows_vault_membership(db_session, world):
    def ids(user_id, scope="all"):
        return {r.id for r in db_session.scalars(visible_reels(resolve_scope(db_session, user_id, scope)))}
    w = world
    assert ids(w.owner_id) >= {w.p.id, w.s.id} and w.b.id not in ids(w.owner_id)
    assert ids(w.bob_user.id) == {w.b.id, w.s.id}
    assert ids(w.carol_user.id) == {w.s.id}
    assert ids(w.bob_user.id, "personal") == {w.b.id}
    assert ids(w.bob_user.id, f"vault:{w.team.id}") == {w.s.id}
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        resolve_scope(db_session, w.bob_user.id, f"vault:{w.owner_vault}")  # not a member: no hint it exists
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):
        resolve_scope(db_session, w.bob_user.id, "everything")


# ---------- IDOR, router by router (bob vs the owner's private P) ----------

def test_reels_router_hides_other_peoples_items(world):
    w, bob, pid = world, world.bob, world.p.id
    assert bob.get(f"/api/reels/{pid}").status_code == 404
    assert bob.patch(f"/api/reels/{pid}", json={"note": "x"}).status_code == 404
    assert bob.patch(f"/api/reels/{pid}", json={"tags": ["x"]}).status_code == 404
    assert bob.delete(f"/api/reels/{pid}").status_code == 404
    assert bob.post(f"/api/reels/{pid}/retry").status_code == 404
    assert bob.get(f"/api/reels/{pid}/related").status_code == 404
    assert bob.put(f"/api/reels/{pid}/vaults", json={"vault_ids": [w.team.id]}).status_code == 404
    assert bob.put(f"/api/reels/{pid}/collections", json={"ids": []}).status_code == 404
    listed = {i["id"] for i in bob.get("/api/reels").json()["items"]}
    assert listed == {w.b.id, w.s.id}
    assert bob.get(f"/api/reels?scope=vault:{w.owner_vault}").status_code == 404
    assert {i["id"] for i in w.owner.get("/api/reels").json()["items"]} >= {w.p.id, w.s.id}
    assert w.owner.get(f"/api/reels/{w.b.id}").status_code == 404  # the instance owner can't read members' items either
    # related never surfaces an invisible neighbour
    assert pid not in {i["id"] for i in bob.get(f"/api/reels/{w.s.id}/related").json()["items"]}


def test_media_router_checks_visibility(world, db_session):
    from app.config import get_settings
    from app.storage import Storage

    st = Storage(get_settings().data_dir)
    thumb = st.reel_dir(world.p.id) / "thumb.jpg"
    thumb.write_bytes(b"\xff\xd8 jpeg")
    world.p.thumb_path, world.p.images = st.relative(thumb), [st.relative(thumb)]
    db_session.flush()
    assert world.owner.get(f"/media/{world.p.id}/thumb").status_code == 200
    assert world.bob.get(f"/media/{world.p.id}/thumb").status_code == 404
    assert world.bob.get(f"/media/{world.p.id}/image/0").status_code == 404
    assert world.bob.get(f"/media/{world.p.id}/video").status_code == 404


def test_search_router_only_finds_visible_items(world, monkeypatch):
    from app.api import search as search_api

    monkeypatch.setattr(search_api, "get_embedder", lambda: world.emb)
    monkeypatch.setattr(search_api, "get_reranker", lambda: None)
    monkeypatch.setattr(search_api, "get_translator", lambda: None)
    monkeypatch.setattr(search_api, "interpret_query", lambda q, t: q)

    def found(client, q, scope="all"):
        return {i["id"] for i in client.get("/api/search", params={"q": q, "scope": scope}).json()["items"]}
    assert world.p.id in found(world.owner, "zanzibar")
    assert world.p.id not in found(world.bob, "zanzibar")
    assert world.s.id in found(world.bob, "teamwork")
    assert world.s.id not in found(world.bob, "teamwork", "personal")
    assert world.bob.get("/api/search", params={"q": "x", "scope": f"vault:{world.owner_vault}"}).status_code == 404


class _Planner:
    def plan(self, question, history):
        return []


class _Answerer:
    uses_owner = True
    uses_vault = True

    def __init__(self):
        self.calls = []

    def stream_answer(self, question, history, sources, owner=None, vault=None):
        self.calls.append({"sources": sources, "owner": owner, "vault": vault})
        yield "ok [1]"


def _ask(client, monkeypatch, emb, question, scope=None):
    from app.api import ask as ask_api
    from app.ask import AskDeps

    answerer = _Answerer()
    monkeypatch.setattr(ask_api, "get_ask_deps", lambda: AskDeps(embedder=emb, planner=_Planner(), answerer=answerer))
    params = {"scope": scope} if scope else {}
    r = client.post("/api/ask", json={"question": question}, params=params)
    return r, answerer


def test_ask_router_retrieves_only_visible_items_and_uses_the_vault_context(world, monkeypatch):
    _, a = _ask(world.bob, monkeypatch, world.emb, "core point")  # every item's key point says it
    ids = {s.reel_id for s in a.calls[0]["sources"]}
    assert ids == {world.b.id, world.s.id}
    _, a = _ask(world.owner, monkeypatch, world.emb, "core point")
    assert {s.reel_id for s in a.calls[0]["sources"]} == {world.p.id, world.s.id}
    assert a.calls[0]["vault"] is None  # not asked in a vault: no vault context
    r, a = _ask(world.bob, monkeypatch, world.emb, "teamwork", scope=f"vault:{world.team.id}")
    assert "event: done" in r.text
    assert {s.reel_id for s in a.calls[0]["sources"]} == {world.s.id}
    assert a.calls[0]["vault"] == {"name": "Team", "context": "We are building a pricing page for a SaaS."}
    r, _ = _ask(world.bob, monkeypatch, world.emb, "x", scope=f"vault:{world.owner_vault}")
    assert r.status_code == 404
    # conversations are private
    mine = world.bob.get("/api/conversations").json()
    assert mine and all(c["scope"] in ("all", f"vault:{world.team.id}") for c in mine)
    assert {c["id"] for c in mine}.isdisjoint({c["id"] for c in world.owner.get("/api/conversations").json()})
    cid = mine[0]["id"]
    assert world.owner.get(f"/api/conversations/{cid}").status_code == 404
    assert world.owner.delete(f"/api/conversations/{cid}").status_code == 404
    r, _ = _ask(world.owner, monkeypatch, world.emb, "follow up")
    assert world.owner.post("/api/ask", json={"question": "q", "conversation_id": cid}).status_code == 404


def test_ask_answer_system_prompt_carries_the_vault_context(monkeypatch):
    import app.ask as ask_mod

    seen = {}

    def fake_stream(prompt, task, model=None, system=None):
        seen["system"] = system
        yield "x"
    monkeypatch.setattr(ask_mod, "stream", fake_stream)
    list(ask_mod.LLMAnswerer().stream_answer("q", [], [], vault={"name": "Team", "context": "pricing page"}))
    assert 'shared vault "Team"' in seen["system"] and "pricing page" in seen["system"]
    list(ask_mod.LLMAnswerer().stream_answer("q", [], []))
    assert "vault" not in seen["system"]  # unchanged without a vault context


def test_save_answer_only_for_own_messages(world, db_session):
    c = Conversation(title="q", user_id=world.owner_id); db_session.add(c); db_session.flush()
    m = Message(conversation_id=c.id, role="assistant", content="An answer"); db_session.add(m); db_session.flush()
    assert world.bob.post(f"/api/messages/{m.id}/save").status_code == 404
    r = world.owner.post(f"/api/messages/{m.id}/save", json={"vaults": ["Team"]})
    assert r.status_code == 201
    reel = db_session.get(Reel, r.json()["id"])
    assert [vi.vault_id for vi in reel.vault_items] == [world.team.id]


def test_today_router_is_scoped(world, db_session):
    for r in (world.p, world.b, world.s):
        r.processed_at = datetime.now(timezone.utc)
    db_session.flush()
    just = {i["id"] for i in world.bob.get("/api/today").json()["just_understood"]}
    assert just == {world.b.id, world.s.id}
    team = world.bob.get(f"/api/today?scope=vault:{world.team.id}").json()
    assert {i["id"] for i in team["just_understood"]} == {world.s.id} and team["scope"] == f"vault:{world.team.id}"


def test_browse_router_counts_only_visible_items(world):
    bob, own = world.bob, world.owner
    assert "tag-zanzibar" not in {t["tag"] for t in bob.get("/api/tags").json()}
    assert "tag-zanzibar" in {t["tag"] for t in own.get("/api/tags").json()}
    assert "secret-cut" not in {t["technique"] for t in bob.get("/api/techniques").json()}
    assert "privatecreator" not in {c["handle"] for c in bob.get("/api/creators").json()}
    assert sum(s["count"] for s in bob.get("/api/sources").json()) == 2
    assert sum(m["count"] for m in bob.get("/api/timeline").json()) == 2
    assert bob.get(f"/api/creators/{world.creator.id}").status_code == 404
    assert bob.post(f"/api/creators/{world.creator.id}/follow", json={"on": True}).status_code == 404
    assert own.get(f"/api/creators/{world.creator.id}").status_code == 200
    assert bob.get("/api/stats").json()["total"] == 2


def test_topics_router_hides_shelves_of_invisible_items(world):
    assert "Secret shelf" not in {t["name"] for t in world.bob.get("/api/topics").json()}
    assert world.bob.get(f"/api/topics/{world.topic.id}").status_code == 404
    assert world.bob.post(f"/api/topics/{world.topic.id}/synthesize").status_code == 404
    assert world.bob.patch(f"/api/topics/{world.topic.id}", json={"name": "Mine"}).status_code == 403
    assert world.bob.delete(f"/api/topics/{world.topic.id}").status_code == 403
    mine = {t["name"]: t["count"] for t in world.owner.get("/api/topics").json()}
    assert mine["Secret shelf"] == 1


def test_digests_router_is_per_vault(world, db_session):
    db_session.add(Digest(vault_id=world.owner_vault, week_start=date(2026, 11, 23), markdown="private"))
    db_session.add(Digest(vault_id=world.team.id, week_start=date(2026, 11, 23), markdown="team week",
                          citations=[{"n": 1, "reel_id": world.s.id}, {"n": 2, "reel_id": world.p.id}]))
    db_session.flush()
    assert world.bob.get("/api/digests").json() == []  # his own personal vault has none
    assert world.bob.get(f"/api/digests?scope=vault:{world.owner_vault}").status_code == 404
    team = world.bob.get(f"/api/digests?scope=vault:{world.team.id}").json()
    assert [d["markdown"] for d in team] == ["team week"]
    assert [c["reel_id"] for c in team[0]["citations"]] == [world.s.id]  # never a citation to an invisible item
    assert [d["markdown"] for d in world.owner.get("/api/digests").json()] == ["private"]


def test_review_and_practice_routers_are_personal(world, db_session):
    ins = world.p.insights[0]
    card = ReviewCard(insight_id=ins.id, user_id=world.owner_id, due_at=datetime.now(timezone.utc))
    prac = Practice(insight_id=ins.id, user_id=world.owner_id, week_start=date(2026, 11, 30))
    db_session.add_all([card, prac]); db_session.flush()
    assert world.bob.post(f"/api/review/{card.id}", json={"grade": "good"}).status_code == 404
    assert world.bob.post(f"/api/insights/{ins.id}/recall", json={"on": True}).status_code == 404
    assert world.bob.post("/api/practice", json={"insight_id": ins.id}).status_code == 404
    assert world.bob.post(f"/api/practice/{prac.id}", json={"status": "done"}).status_code == 404
    assert world.bob.get("/api/practice/week").json() == []
    assert world.bob.get("/api/review/today").json()["cards"] == []


def test_learning_router_drops_invisible_refs(world, db_session):
    ins = world.p.insights[0]
    assert world.bob.patch(f"/api/insights/{ins.id}", json={"feedback": "not_useful"}).status_code == 404
    out = world.bob.post("/api/events", json={"events": [
        {"kind": "item_open", "reel_id": world.p.id}, {"kind": "item_open", "reel_id": world.s.id}]}).json()
    assert out["recorded"] == 2
    evs = db_session.scalars(select(Event).where(Event.user_id == world.bob_user.id).order_by(Event.id)).all()
    assert [e.reel_id for e in evs] == [None, world.s.id]
    assert world.bob.get("/api/profile").json()["signals_total"] == 2
    assert world.owner.get("/api/profile").json()["signals_total"] == 0


def test_collections_router_is_personal(world, db_session):
    c = Collection(user_id=world.owner_id, name="Owner's shelf"); db_session.add(c); db_session.flush()
    assert world.bob.get("/api/collections").json() == []
    assert world.bob.patch(f"/api/collections/{c.id}", json={"name": "x"}).status_code == 404
    world.bob.delete(f"/api/collections/{c.id}")
    assert db_session.get(Collection, c.id) is not None
    # bob can't file into the owner's collection even on a shared item
    r = world.bob.put(f"/api/reels/{world.s.id}/collections", json={"ids": [c.id]}).json()
    assert r["collections"] == []
    mine = world.bob.post("/api/collections", json={"name": "Owner's shelf"}).json()  # same name: fine, per user
    assert world.bob.put(f"/api/reels/{world.s.id}/collections", json={"ids": [mine["id"]]}).json()["collections"]
    assert world.owner.get(f"/api/reels/{world.s.id}").json()["collections"] == []


def test_export_router_exports_only_visible_items(world):
    import io
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(world.bob.get("/api/export.zip").content))
    text = "".join(z.read(n).decode(errors="ignore") for n in z.namelist() if n.endswith(".md"))
    assert "quokka" in text and "teamwork" in text and "zanzibar" not in text and "Secret shelf" not in text


def test_vaults_router_hides_other_peoples_vaults(world):
    bob, ov = world.bob, world.owner_vault
    assert bob.get(f"/api/vaults/{ov}").status_code == 404
    assert bob.patch(f"/api/vaults/{ov}", json={"name": "Mine now"}).status_code == 404
    assert bob.delete(f"/api/vaults/{ov}").status_code == 404
    assert bob.post(f"/api/vaults/{ov}/members", json={"user_id": world.bob_user.id}).status_code == 404
    assert bob.patch(f"/api/vaults/{ov}/items/{world.p.id}", json={"note": "x"}).status_code == 404
    assert {v["name"] for v in bob.get("/api/vaults").json()} == {"Personal", "Team"}


def test_owner_only_routers(world):
    for method, path, kw in (("get", "/api/admin/users", {}), ("get", "/api/config", {}),
                             ("get", "/api/topic-suggestions", {}), ("post", "/api/reels/reprocess-all", {}),
                             ("post", "/api/invites", {"json": {}}), ("patch", f"/api/admin/users/{world.owner_id}",
                                                                     {"json": {"disabled": True}})):
        assert getattr(world.bob, method)(path, **kw).status_code == 403, path
    assert world.owner.get("/api/admin/users").status_code == 200


# ---------- roles ----------

def test_viewer_can_read_and_keep_a_private_note_but_not_change_the_item(world, db_session):
    carol, sid = world.carol, world.s.id
    assert carol.get(f"/api/reels/{sid}").json()["can_edit"] is False
    assert carol.patch(f"/api/reels/{sid}", json={"tags": ["x"]}).status_code == 403
    assert carol.delete(f"/api/reels/{sid}").status_code == 403
    assert carol.post(f"/api/reels/{sid}/retry").status_code == 403
    assert carol.patch(f"/api/vaults/{world.team.id}", json={"context": "x"}).status_code == 403
    assert carol.patch(f"/api/vaults/{world.team.id}/items/{sid}", json={"note": "x"}).status_code == 403
    assert carol.patch(f"/api/insights/{world.s.insights[0].id}", json={"feedback": "not_useful"}).status_code == 403
    assert carol.patch(f"/api/reels/{sid}", json={"note": "carol's own thought"}).status_code == 200
    assert world.bob.get(f"/api/reels/{sid}").json()["note"] is None  # notes are private
    assert world.bob.get(f"/api/reels/{sid}").json()["can_edit"] is True


def test_editor_cant_manage_members_and_vault_needs_an_owner(world):
    bob, tid = world.bob, world.team.id
    assert bob.post(f"/api/vaults/{tid}/members", json={"user_id": world.carol_user.id, "role": "owner"}).status_code == 403
    assert bob.post("/api/invites", json={"vault_id": tid}).status_code == 403
    assert bob.delete(f"/api/vaults/{tid}").status_code == 403
    own = world.owner
    assert own.delete(f"/api/vaults/{tid}/members/{world.owner_id}").status_code == 422  # last owner can't leave
    assert own.patch(f"/api/vaults/{tid}/members/{world.carol_user.id}", json={"role": "editor"}).status_code == 200
    assert bob.delete(f"/api/vaults/{tid}/members/{world.bob_user.id}").status_code == 204  # leaving is fine
    assert bob.get(f"/api/reels/{world.s.id}").status_code == 404  # …and the vault's items go with it


# ---------- sharing into vaults ----------

def test_share_to_vaults_by_name_and_instant_add_of_an_existing_save(world, db_session):
    w = world
    r = w.bob.post("/api/reels", json={"text": "https://example.com/fresh", "vaults": ["Team", "personal"]})
    assert r.status_code == 201 and r.json()["duplicate"] is False
    new = db_session.get(Reel, r.json()["id"])
    assert sorted(vi.vault_id for vi in new.vault_items) == sorted(r.json()["vault_ids"])
    assert w.carol.post("/api/reels", json={"text": "https://example.com/x", "vaults": ["Team"]}).status_code == 403
    assert w.bob.post("/api/reels", json={"text": "https://example.com/y", "vaults": ["Nope"]}).status_code == 422
    assert w.bob.post("/api/reels", json={"text": "https://example.com/y",
                                          "vaults": [w.owner_vault]}).status_code == 422  # not his: unknown
    # the owner's P (already understood) shared by bob: instant, no reprocessing, bob gets his own Recall cards
    from app.sources import parse_source

    w.p.source_key = parse_source(w.p.url).key; db_session.flush()
    jobs_before = db_session.query(Job).count()
    r = w.bob.post("/api/reels", json={"text": w.p.url, "note": "bob's reason"})
    body = r.json()
    assert r.status_code == 201 and body["id"] == w.p.id and body["duplicate"] is False and body["status"] == "ready"
    assert db_session.query(Job).count() == jobs_before
    assert w.bob.get(f"/api/reels/{w.p.id}").json()["note"] == "bob's reason"
    assert w.owner.get(f"/api/reels/{w.p.id}").json()["note"] is None
    assert db_session.scalar(select(ReviewCard).where(ReviewCard.user_id == w.bob_user.id,
                                                      ReviewCard.insight_id == w.p.insights[0].id))
    again = w.bob.post("/api/reels", json={"text": w.p.url})
    assert again.status_code == 200 and again.json()["duplicate"] is True


def test_put_reel_vaults_adds_instantly_and_deletes_only_when_in_no_vault(world, db_session):
    w = world
    out = w.owner.put(f"/api/reels/{w.p.id}/vaults", json={"vault_ids": [w.owner_vault, w.team.id]}).json()
    assert {v["name"] for v in out["vaults"]} == {"Personal", "Team"}
    assert w.bob.get(f"/api/reels/{w.p.id}").status_code == 200  # now visible to the team
    assert w.carol.put(f"/api/reels/{w.p.id}/vaults", json={"vault_ids": []}).json()["vaults"] == \
        [v for v in w.carol.get(f"/api/reels/{w.p.id}").json()["vaults"]]  # viewer: nothing she can change
    out = w.owner.put(f"/api/reels/{w.p.id}/vaults", json={"vault_ids": [w.team.id]}).json()
    assert [v["name"] for v in out["vaults"]] == ["Team"] and db_session.get(Reel, w.p.id) is not None
    assert w.bob.put(f"/api/reels/{w.p.id}/vaults", json={"vault_ids": []}).json()["deleted"] is True
    db_session.expire_all()
    assert db_session.get(Reel, w.p.id) is None


def test_delete_removes_from_my_vaults_only(world, db_session):
    w = world
    w.owner.put(f"/api/reels/{w.p.id}/vaults", json={"vault_ids": [w.owner_vault, w.team.id]})
    assert w.owner.delete(f"/api/reels/{w.p.id}?vault_id={w.owner_vault}").status_code == 204
    db_session.expire_all()
    assert [vi.vault_id for vi in db_session.get(Reel, w.p.id).vault_items] == [w.team.id]
    assert w.owner.delete(f"/api/reels/{w.p.id}?vault_id={w.owner_vault}").status_code == 404


def test_vault_note_is_shared_with_members_and_searchable_only_there(world, db_session, monkeypatch):
    from app.api import search as search_api
    from app.pipeline.index import index_step

    assert world.bob.patch(f"/api/vaults/{world.team.id}/items/{world.s.id}",
                           json={"note": "flamingo pricing tier"}).status_code == 200
    detail = world.carol.get(f"/api/reels/{world.s.id}").json()
    assert next(v for v in detail["vaults"] if v["id"] == world.team.id)["note"] == "flamingo pricing tier"
    world.owner.patch(f"/api/reels/{world.s.id}", json={"note": "walrus private thought"})
    s = db_session.get(Reel, world.s.id)
    index_step(db_session, s, world.emb)
    s.status = "ready"; db_session.flush()  # the note changes queued a re-index; this test ran it
    monkeypatch.setattr(search_api, "get_embedder", lambda: world.emb)
    monkeypatch.setattr(search_api, "get_reranker", lambda: None)
    monkeypatch.setattr(search_api, "interpret_query", lambda q, t: q)
    monkeypatch.setattr(search_api, "get_translator", lambda: None)

    def hits(client, q):
        return {i["id"] for i in client.get("/api/search", params={"q": q}).json()["items"]}
    assert world.s.id in hits(world.carol, "flamingo")       # the vault note: every member
    assert world.s.id in hits(world.owner, "walrus")         # a private note: its writer…
    assert world.s.id not in hits(world.bob, "walrus")       # …and nobody else, though bob sees the item


# ---------- per-user Recall ----------

def test_two_members_study_the_same_item_on_independent_schedules(world, db_session):
    ins = world.s.insights[0]
    for c in (world.owner, world.bob):
        assert c.post(f"/api/insights/{ins.id}/recall", json={"on": True}).json()["in_recall"] is True
    mine = {c.user_id: c for c in db_session.scalars(select(ReviewCard).where(ReviewCard.insight_id == ins.id))}
    assert set(mine) == {world.owner_id, world.bob_user.id}
    bob_card = world.bob.get("/api/review/today").json()["cards"]
    assert [c["id"] for c in bob_card] == [mine[world.bob_user.id].id]
    assert world.bob.post(f"/api/review/{mine[world.owner_id].id}", json={"grade": "good"}).status_code == 404
    assert world.bob.post(f"/api/review/{mine[world.bob_user.id].id}", json={"grade": "forgot"}).status_code == 200
    world.owner.post(f"/api/review/{mine[world.owner_id].id}", json={"grade": "good"})
    db_session.expire_all()
    a, b = db_session.get(ReviewCard, mine[world.owner_id].id), db_session.get(ReviewCard, mine[world.bob_user.id].id)
    assert a.reps == b.reps == 1 and a.due_at > b.due_at and b.lapses == 1 and a.lapses == 0
    assert world.carol.get(f"/api/reels/{world.s.id}").json()["insights"][0]["in_recall"] is False
    world.bob.post(f"/api/insights/{ins.id}/recall", json={"on": False})
    assert world.owner.get(f"/api/reels/{world.s.id}").json()["insights"][0]["in_recall"] is True


def test_reprocess_keeps_every_members_cards_and_practices(world, db_session, tmp_path):
    from app.pipeline.understand import understand_step
    from app.storage import Storage
    from tests.fakes import FakeAnalyzer, analysis, insight

    r = world.s
    a = analysis(insights=[insight("Anchor prices high first", "core"), insight("Detail", "supporting")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a)); db_session.flush()
    core = r.insights[0]
    assert {c.user_id for c in core.cards} == {world.owner_id}  # the saver gets the core point in Recall
    from app.review import ensure_card, schedule
    schedule(ensure_card(core, world.bob_user.id), "good")
    db_session.add(Practice(insight_id=core.id, user_id=world.bob_user.id, week_start=date(2026, 11, 30)))
    db_session.flush(); db_session.refresh(core)
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a)); db_session.flush()
    core = r.insights[0]
    assert {c.user_id: c.reps for c in core.cards} == {world.owner_id: 0, world.bob_user.id: 1}
    assert [p.user_id for p in core.practices] == [world.bob_user.id]


# ---------- shared contexts: understand, syntheses, digests ----------

def test_understand_gets_shared_vault_contexts_as_background(world, db_session, tmp_path):
    from app.pipeline.understand import build_prompt, understand_step
    from app.storage import Storage
    from tests.fakes import FakeAnalyzer

    fa = FakeAnalyzer()
    fa.uses_vaults = True
    understand_step(db_session, world.s, Storage(tmp_path), fa)
    assert fa.last_kwargs["vault_contexts"] == [{"name": "Team", "context": "We are building a pricing page for a SaaS."}]
    understand_step(db_session, world.p, Storage(tmp_path), fa)
    assert "vault_contexts" not in fa.last_kwargs  # a personal save: the prompt is unchanged
    base = dict(frame_names=[], transcript="", transcript_en="", caption=None, note=None, screen_text="",
                existing_topics=[])
    assert build_prompt(**base) == build_prompt(**base, vault_contexts=[])
    assert "<shared_vaults>" in build_prompt(**base, vault_contexts=[{"name": "Team", "context": "pricing"}])


def test_topic_synthesis_is_per_vault_and_cites_only_that_vault(world, db_session):
    from app.synthesis import synthesize_topic

    t = Topic(name="Pricing"); db_session.add(t); db_session.flush()
    world.p.topics, world.s.topics = [t], [t]
    db_session.flush()

    class Synth:
        def __init__(self): self.calls = []

        def synthesize(self, topic, sources, vault=None):
            self.calls.append((sources, vault))
            return "- point [1]"
    fs = Synth()
    synthesize_topic(db_session, t.id, fs, vault_id=world.team.id)
    sources, vault = fs.calls[-1]
    assert [s.reel_id for s in sources] == [world.s.id] and vault["context"].startswith("We are building")
    synthesize_topic(db_session, t.id, fs, vault_id=world.owner_vault)
    assert [s.reel_id for s in fs.calls[-1][0]] == [world.p.id] and fs.calls[-1][1] is None
    team = world.bob.get(f"/api/topics/{t.id}?scope=vault:{world.team.id}").json()
    assert team["synthesis"] == "- point [1]" and team["synthesis_vault_id"] == world.team.id
    assert [c["reel_id"] for c in team["synthesis_citations"]] == [world.s.id]
    own = world.bob.get(f"/api/topics/{t.id}").json()  # bob's personal vault: nothing written yet
    assert own["synthesis"] is None and own["count"] == 1
    assert world.bob.post(f"/api/topics/{t.id}/synthesize?vault_id={world.team.id}").json()["vault_id"] == world.team.id
    assert world.bob.post(f"/api/topics/{t.id}/synthesize?vault_id={world.owner_vault}").status_code == 404


def test_weekly_digest_is_per_vault(world, db_session, monkeypatch):
    from app.config import get_settings
    from app.digest import build_digest, enqueue_due_digest

    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    week = date(2026, 11, 16)
    at = datetime(2026, 11, 17, 9, tzinfo=timezone.utc)
    for r in (world.p, world.s, world.b):
        for vi in r.vault_items:
            vi.added_at = at
    db_session.flush()

    class Synth:
        def synthesize(self, label, sources, vault=None):
            self.sources, self.vault = sources, vault
            return "week [1]"
    s = Synth()
    d = build_digest(db_session, week, s, vault_id=world.team.id)
    assert [x.reel_id for x in s.sources] == [world.s.id] and d.vault_id == world.team.id and s.vault
    build_digest(db_session, week, s)  # no vault: the owner's personal vault, as before vaults
    assert [x.reel_id for x in s.sources] == [world.p.id] and s.vault is None
    monkeypatch.setattr("app.digest.digest_due_week", lambda session, today=None, vault_id=None: week)
    enqueue_due_digest(db_session)
    kinds = set(db_session.scalars(select(Job.kind).where(Job.kind.startswith("digest:"))))
    assert {f"digest:{week.isoformat()}@{v}" for v in (world.team.id, world.owner_vault)} <= kinds


def test_profiles_are_per_user(world, db_session):
    from app.profile import build_profile, gather_inputs, owner_context

    world.bob.post("/api/events", json={"events": [{"kind": "search_click", "reel_id": world.b.id,
                                                    "data": {"q": "quokka facts"}}]})
    bob_in = gather_inputs(db_session, user_id=world.bob_user.id)
    own_in = gather_inputs(db_session, user_id=world.owner_id)
    assert bob_in["searches"] == ["quokka facts"] and own_in["searches"] == []
    assert "zanzibar title" not in bob_in["recent_titles"] and "zanzibar title" in own_in["recent_titles"]

    class W:
        def write(self, evidence): return {"markdown": "Bob likes quokkas", "prompt_context": "Bob likes quokkas."}
    build_profile(db_session, W(), user_id=world.bob_user.id)
    assert owner_context(db_session, world.bob_user.id) == "Bob likes quokkas."
    assert "quokka" not in owner_context(db_session, world.owner_id)
    assert world.bob.get("/api/profile").json()["markdown"] == "Bob likes quokkas"
    assert world.owner.get("/api/profile").json()["markdown"] == ""


def test_retry_failed_only_touches_saves_you_can_edit(db_session, world):
    w = world
    for r in (w.p, w.b, w.s):
        r.status, r.error_code = "failed", "ai"
    db_session.flush()

    def statuses():
        for r in (w.p, w.b, w.s):
            db_session.refresh(r)
        return [r.status for r in (w.p, w.b, w.s)]
    assert w.carol.post("/api/reels/retry-failed").json() == {"queued": 0, "skipped": 0}  # only views Team
    assert statuses() == ["failed", "failed", "failed"]
    assert w.bob.post("/api/reels/retry-failed").json() == {"queued": 2, "skipped": 0}
    assert statuses() == ["failed", "queued", "queued"]
