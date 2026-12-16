"""Regression tests for bugs found in the public-release audit (members, vaults, creators, push, collections)."""
import base64

from app.models import Collection, Creator, Reel, ReelCollection, Vault, VaultItem, VaultMember
from app.vaults import personal_vault_id

P256DH = base64.urlsafe_b64encode(b"\x04" + bytes(range(64))).rstrip(b"=").decode()
AUTH = base64.urlsafe_b64encode(bytes(16)).rstrip(b"=").decode()


def _team(db, owner_id, *members):
    v = Vault(name="Team", kind="shared", created_by=owner_id)
    db.add(v)
    db.flush()
    db.add(VaultMember(vault_id=v.id, user_id=owner_id, role="owner"))
    for uid, role in members:
        db.add(VaultMember(vault_id=v.id, user_id=uid, role=role))
    db.flush()
    return v


def test_re_adding_the_last_owner_with_a_lower_role_is_refused(authed, db_session, owner_id):
    """POST /members for someone already in the vault changes their role: it must not demote the only owner."""
    team = _team(db_session, owner_id)
    r = authed.post(f"/api/vaults/{team.id}/members", json={"user_id": owner_id, "role": "viewer"})
    assert r.status_code == 422
    assert db_session.get(VaultMember, (team.id, owner_id)).role == "owner"


def test_following_a_creator_someone_unfollowed_makes_you_the_follower(authed, db_session, member, owner_id):
    """New posts go to the follower's personal vault: a fresh follow must not keep feeding the previous follower."""
    bob_user, bob = member("Bob")
    c = Creator(platform="youtube", handle="h", followed=False, followed_by_id=bob_user.id)  # Bob followed, then stopped
    db_session.add(c)
    db_session.flush()
    assert authed.post(f"/api/creators/{c.id}/follow", json={"on": True}).json()["followed"] is True
    db_session.refresh(c)
    assert c.followed and c.followed_by_id == owner_id


def test_a_member_cannot_stop_someone_elses_follow(authed, db_session, member, owner_id):
    bob_user, bob = member("Bob")
    c = Creator(platform="youtube", handle="h2")
    db_session.add(c)
    db_session.flush()
    r = Reel(source_key="yt:h2a", url="u", kind="youtube", status="ready", creator_id=c.id,
             vault_items=[VaultItem(vault_id=_team(db_session, owner_id, (bob_user.id, "editor")).id, added_by=owner_id)])
    db_session.add(r)
    db_session.flush()
    assert authed.post(f"/api/creators/{c.id}/follow", json={"on": True}).status_code == 200
    assert bob.post(f"/api/creators/{c.id}/follow", json={"on": False}).status_code == 403
    db_session.refresh(c)
    assert c.followed and c.followed_by_id == owner_id
    assert authed.post(f"/api/creators/{c.id}/follow", json={"on": False}).json()["followed"] is False


def test_push_endpoint_on_a_private_address_is_refused(authed, monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_URLS", raising=False)
    for endpoint in ("https://127.0.0.1:8443/x", "https://localhost/x", "https://10.0.0.5/push", "https://[::1]/p"):
        sub = {"endpoint": endpoint, "keys": {"p256dh": P256DH, "auth": AUTH}}
        assert authed.post("/api/push/subscribe", json=sub).status_code == 422, endpoint
    ok = {"endpoint": "https://8.8.8.8/fcm/send/abc", "keys": {"p256dh": P256DH, "auth": AUTH}}
    assert authed.post("/api/push/subscribe", json=ok).status_code == 200


def test_listing_by_someone_elses_collection_shows_nothing(authed, db_session, member, owner_id):
    """Collections are private: ?collection_id= of another user's collection must not reveal what is in it."""
    bob_user, bob = member("Bob")
    team = _team(db_session, owner_id, (bob_user.id, "editor"))
    r = Reel(source_key="web:shared", url="https://example.com/s", kind="web", status="ready", title="Shared",
             vault_items=[VaultItem(vault_id=team.id, added_by=owner_id)])
    mine = Collection(user_id=owner_id, name="Secret plans")
    db_session.add_all([r, mine])
    db_session.flush()
    db_session.add(ReelCollection(reel_id=r.id, collection_id=mine.id, source="user"))
    db_session.flush()
    assert [x["id"] for x in authed.get(f"/api/reels?collection_id={mine.id}").json()["items"]] == [r.id]
    assert bob.get(f"/api/reels?collection_id={mine.id}").json()["items"] == []
    assert personal_vault_id(db_session, bob_user.id)  # bob is a normal member with his own vault


def test_research_sources_keep_only_web_links():
    """Deeper's source links come from third-party search results and are opened by the app: http(s) only."""
    from app.research import Source, _sources_out

    out = _sources_out([Source("ok", "https://doi.org/10.1/x", ""), Source("bad", "javascript:alert(1)", ""),
                        Source("data", " data:text/html,<b>x</b>", "")])
    assert [s["url"] for s in out] == ["https://doi.org/10.1/x", None, None]


def test_linked_images_and_videos_are_size_capped(tmp_path, monkeypatch):
    """An image/video URL taken from a saved page or post is streamed with a cap, not read whole into memory."""
    import httpx

    from app.pipeline import fetchers

    monkeypatch.setattr(fetchers, "MAX_IMAGE_BYTES", 1000)
    monkeypatch.setattr(fetchers, "MAX_VIDEO_BYTES", 1000)

    def handler(request):
        body = b"\x89PNG" + b"0" * (5000 if request.url.path.startswith("/big") else 100)
        if request.url.path == "/big-chunked":  # no content-length: only the streamed count can catch it
            return httpx.Response(200, headers={"content-type": "image/png"}, content=iter([body[:600], body[600:]]))
        return httpx.Response(200, headers={"content-type": "image/png"}, content=body)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert fetchers.save_image(http, "https://x.test/small.png", tmp_path, "ok") == tmp_path / "ok.png"
    assert (tmp_path / "ok.png").stat().st_size == 104
    assert fetchers.save_image(http, "https://x.test/big.png", tmp_path, "big") is None
    assert fetchers.save_image(http, "https://x.test/big-chunked", tmp_path, "chunked") is None
    assert not (tmp_path / "chunked.png").exists()
    assert fetchers.save_video(http, "https://x.test/big-chunked", tmp_path / "v.mp4") is None
    assert not (tmp_path / "v.mp4").exists()
    assert fetchers.save_video(http, "https://x.test/small", tmp_path / "s.mp4") == tmp_path / "s.mp4"


def test_negative_paging_values_are_clamped_not_500(authed):
    assert authed.get("/api/reels?offset=-5").status_code == 200
    assert authed.get("/api/digests?limit=-1").status_code == 200


def test_vault_invite_stops_working_when_its_maker_is_no_longer_a_vault_owner(authed, client, member, db_session):
    """Bob (co-owner) makes an owner-level invite link, then is removed from the vault: the link must not let anyone
    in (the remaining owners can't even see Bob's links to revoke them)."""
    from fastapi.testclient import TestClient

    bob_user, bob = member("Bob")
    team = bob.post("/api/vaults", json={"name": "Club"}).json()
    owner_id = authed.get("/api/me").json()["user"]["id"]
    assert bob.post(f"/api/vaults/{team['id']}/members", json={"user_id": owner_id, "role": "owner"}).status_code == 201
    inv = bob.post("/api/invites", json={"vault_id": team["id"], "role": "owner", "name": "Eve"}).json()
    assert authed.delete(f"/api/vaults/{team['id']}/members/{bob_user.id}").status_code == 204
    guest = TestClient(client.app)
    assert guest.get("/api/invites/preview", params={"token": inv["token"]}).status_code == 404
    assert guest.post("/api/invites/redeem", json={"token": inv["token"]}).status_code == 404
    # while the maker is still an owner, the link works
    inv2 = authed.post("/api/invites", json={"vault_id": team["id"], "role": "viewer", "name": "Ok"}).json()
    assert TestClient(client.app).post("/api/invites/redeem", json={"token": inv2["token"]}).status_code == 200
