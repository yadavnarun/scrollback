"""Members and sign-in: APP_TOKEN login (cookie + Bearer), device sessions, personal access tokens, invite and
device links (single use, expiring, rate limited), the legacy cookie, /api/me, and the owner's user admin."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import ApiToken, DeviceSession, Invite, User, Vault, VaultMember


def _fresh(client) -> TestClient:
    return TestClient(client.app)


def test_owner_login_makes_a_revocable_device_session(client, db_session, owner_id):
    r = client.post("/api/login", json={"token": "test-token", "device_name": "My laptop"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"
    me = client.get("/api/me").json()
    assert me["user"]["id"] == owner_id and me["auth"] == "session" and me["vaults"][0]["kind"] == "personal"
    sessions = client.get("/api/me/sessions").json()
    assert [s["label"] for s in sessions] == ["My laptop"] and sessions[0]["current"] is True
    ds = db_session.get(DeviceSession, sessions[0]["id"])
    assert len(ds.token_hash) == 64 and "test-token" not in ds.token_hash  # only a hash is stored
    assert client.delete(f"/api/me/sessions/{ds.id}").status_code == 204
    assert client.get("/api/me").status_code == 401  # revoked server-side: the cookie is dead


def test_bearer_app_token_and_logout(client):
    assert client.get("/api/me", headers={"Authorization": "Bearer test-token"}).json()["auth"] == "app_token"
    assert client.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    client.post("/api/login", json={"token": "test-token"})
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/me").status_code == 401


def test_legacy_owner_cookie_still_works_and_is_upgraded(client, db_session):
    from app.auth import COOKIE, _serializer
    from app.config import get_settings

    client.cookies.set(COOKIE, _serializer(get_settings()).dumps("owner"))
    r = client.get("/api/me")
    assert r.status_code == 200 and r.json()["user"]["role"] == "owner"
    assert COOKIE in r.cookies  # replaced by a server-side session…
    assert client.get("/api/me").json()["auth"] == "session"  # …that later requests use
    assert len(client.get("/api/me/sessions").json()) == 1


def test_personal_access_tokens(authed, db_session):
    made = authed.post("/api/me/tokens", json={"name": "Chrome extension"}).json()
    assert made["token"].startswith("sbp_") and made["prefix"] == made["token"][:10]
    listed = authed.get("/api/me/tokens").json()
    assert [t["name"] for t in listed] == ["Chrome extension"] and "token" not in listed[0]
    other = _fresh(authed)
    other.headers["Authorization"] = f"Bearer {made['token']}"
    assert other.get("/api/me").json()["auth"] == "token"
    assert other.post("/api/reels", json={"text": "https://example.com/from-the-extension"}).status_code == 201
    assert authed.delete(f"/api/me/tokens/{made['id']}").status_code == 204
    assert other.get("/api/me").status_code == 401


def test_tokens_and_sessions_of_others_cant_be_revoked(authed, member, db_session):
    bob_user, bob = member("Bob")
    tid = db_session.scalar(select(ApiToken.id).where(ApiToken.user_id == bob_user.id))
    assert authed.delete(f"/api/me/tokens/{tid}").status_code == 404
    ds = DeviceSession(user_id=bob_user.id, token_hash="x" * 64); db_session.add(ds); db_session.flush()
    assert authed.delete(f"/api/me/sessions/{ds.id}").status_code == 404


def test_invite_to_a_vault_creates_the_member_and_signs_the_device_in(authed, client, db_session, owner_id):
    team = authed.post("/api/vaults", json={"name": "Family", "context": "Recipes we want to cook"}).json()
    inv = authed.post("/api/invites", json={"vault_id": team["id"], "role": "editor", "name": "Asha"}).json()
    assert inv["path"] == f"/join/{inv['token']}" and inv["status"] == "active"
    assert db_session.get(Invite, inv["id"]).token_hash != inv["token"]
    guest = _fresh(client)
    pre = guest.get("/api/invites/preview", params={"token": inv["token"]}).json()
    assert pre["vault_name"] == "Family" and pre["kind"] == "member" and pre["name"] == "Asha"
    r = guest.post("/api/invites/redeem", json={"token": inv["token"], "device_name": "Asha's phone"})
    assert r.status_code == 200 and r.json()["joined_existing"] is False
    me = guest.get("/api/me").json()
    assert me["user"]["name"] == "Asha" and me["user"]["role"] == "member"
    assert {(v["name"], v["kind"], v["role"]) for v in me["vaults"]} == {("Personal", "personal", "owner"),
                                                                          ("Family", "shared", "editor")}
    # single use
    again = _fresh(client).post("/api/invites/redeem", json={"token": inv["token"], "name": "Mallory"})
    assert again.status_code == 404
    assert {u["name"] for u in authed.get("/api/users").json()} >= {"Owner", "Asha"}
    assert authed.get("/api/invites").json()[0]["status"] == "used"


def test_vault_invite_opened_by_someone_signed_in_just_adds_them(authed, member, db_session):
    bob_user, bob = member("Bob")
    team = authed.post("/api/vaults", json={"name": "Study group"}).json()
    inv = authed.post("/api/invites", json={"vault_id": team["id"], "role": "viewer"}).json()
    r = bob.post("/api/invites/redeem", json={"token": inv["token"]}).json()
    assert r["joined_existing"] is True and r["user"]["id"] == bob_user.id
    assert db_session.get(VaultMember, (team["id"], bob_user.id)).role == "viewer"


def test_expired_and_revoked_invites_fail(authed, client, db_session):
    inv = authed.post("/api/invites", json={"name": "Late"}).json()
    db_session.get(Invite, inv["id"]).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.flush()
    assert _fresh(client).post("/api/invites/redeem", json={"token": inv["token"]}).status_code == 404
    inv2 = authed.post("/api/invites", json={}).json()
    assert authed.delete(f"/api/invites/{inv2['id']}").status_code == 204
    assert _fresh(client).post("/api/invites/redeem", json={"token": inv2["token"], "name": "X"}).status_code == 404


def test_only_the_instance_owner_or_a_vault_owner_can_invite(authed, member):
    _, bob = member("Bob")
    assert bob.post("/api/invites", json={}).status_code == 403  # to the server: instance owner only
    mine = bob.post("/api/vaults", json={"name": "Bob's club"}).json()
    assert bob.post("/api/invites", json={"vault_id": mine["id"]}).status_code == 201  # bob owns this vault
    personal = authed.get("/api/me").json()["personal_vault_id"]
    assert authed.post("/api/invites", json={"vault_id": personal}).status_code == 422  # personal: never shared
    assert bob.post("/api/invites", json={"vault_id": personal}).status_code == 404


def test_redemption_and_login_are_rate_limited(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings().members, "max_failed_logins", 3)
    for _ in range(3):
        assert client.post("/api/invites/redeem", json={"token": "guess", "name": "x"}).status_code == 404
    assert client.post("/api/invites/redeem", json={"token": "guess", "name": "x"}).status_code == 429
    for _ in range(3):
        assert client.post("/api/login", json={"token": "wrong"}).status_code == 401
    r = client.post("/api/login", json={"token": "test-token"})
    assert r.status_code == 429 and "Retry-After" in r.headers  # even the right code waits once locked


def test_sign_in_another_device(authed, member, client):
    bob_user, bob = member("Bob")
    link = bob.post("/api/me/device-link").json()
    assert link["kind"] == "device"
    phone = _fresh(client)
    assert phone.get("/api/invites/preview", params={"token": link["token"]}).json()["kind"] == "device"
    assert phone.post("/api/invites/redeem", json={"token": link["token"]}).status_code == 200
    assert phone.get("/api/me").json()["user"]["id"] == bob_user.id
    assert _fresh(client).post("/api/invites/redeem", json={"token": link["token"]}).status_code == 404
    assert [s["current"] for s in bob.get("/api/me/sessions").json()] == [False]  # bob (a token) sees the phone


def test_admin_disables_a_member_everywhere(authed, member, db_session):
    bob_user, bob = member("Bob")
    users = {u["name"]: u for u in authed.get("/api/admin/users").json()}
    assert users["Bob"]["tokens"] == 1 and users["Bob"]["vaults"] == 1
    assert authed.patch(f"/api/admin/users/{bob_user.id}", json={"disabled": True}).json()["disabled"] is True
    assert bob.get("/api/me").status_code == 401
    assert authed.patch(f"/api/admin/users/{users['Owner']['id']}", json={"disabled": True}).status_code == 422
    authed.patch(f"/api/admin/users/{bob_user.id}", json={"disabled": False})
    assert bob.get("/api/me").status_code == 401  # tokens were revoked when disabled
    assert authed.delete(f"/api/admin/users/{bob_user.id}/sessions").status_code == 204


def test_me_and_vault_crud(authed, member, db_session):
    bob_user, bob = member("Bob")
    v = authed.post("/api/vaults", json={"name": "  Team  ", "context": "Our startup's research"}).json()
    assert v["name"] == "Team" and v["kind"] == "shared" and v["role"] == "owner" and v["members"][0]["role"] == "owner"
    added = authed.post(f"/api/vaults/{v['id']}/members", json={"user_id": bob_user.id, "role": "viewer"}).json()
    assert {m["name"]: m["role"] for m in added["members"]} == {"Owner": "owner", "Bob": "viewer"}
    me = bob.get("/api/me").json()
    team = next(x for x in me["vaults"] if x["id"] == v["id"])
    assert team["role"] == "viewer" and team["member_count"] == 2 and team["context"] == "Our startup's research"
    assert authed.patch(f"/api/vaults/{v['id']}", json={"context": "New focus"}).json()["context"] == "New focus"
    assert authed.patch("/api/me", json={"name": "Narun"}).json()["name"] == "Narun"
    personal = me["personal_vault_id"]
    assert bob.delete(f"/api/vaults/{personal}").status_code == 422
    r = authed.post("/api/reels", json={"text": "https://example.com/only-in-team", "vaults": [v["id"]]}).json()
    assert authed.delete(f"/api/vaults/{v['id']}").status_code == 204
    from app.models import Reel

    db_session.expire_all()
    assert db_session.get(Reel, r["id"]) is None and db_session.get(Vault, v["id"]) is None  # in no other vault


def test_every_new_user_gets_a_personal_vault(db_session):
    from app.vaults import create_user, personal_vault

    u = create_user(db_session, "Zed")
    v = personal_vault(db_session, u.id)
    assert v.kind == "personal" and db_session.get(VaultMember, (v.id, u.id)).role == "owner"
    assert db_session.scalar(select(User).where(User.id == u.id)).role == "member"
