from sqlalchemy import func, select

from app.models import Job, Reel

URL = "https://www.instagram.com/reel/ABC123xyz/?igsh=one"


def test_share_creates_queued_reel_and_job(authed, db_session, owner_id, owner_vault):
    r = authed.post("/api/reels", json={"text": f"look {URL}", "note": "the loss aversion bit"})
    assert r.status_code == 201
    body = r.json()
    assert body["duplicate"] is False and body["status"] == "queued"
    reel = db_session.get(Reel, body["id"])
    assert reel.source_key == "ig:ABC123xyz" and reel.kind == "instagram" and reel.note_of(owner_id) == "the loss aversion bit"
    assert body["vault_ids"] == [owner_vault] and [vi.vault_id for vi in reel.vault_items] == [owner_vault]
    assert db_session.scalar(select(func.count()).select_from(Job).where(Job.reel_id == reel.id)) == 1


def test_duplicate_share(authed, db_session):
    first = authed.post("/api/reels", json={"text": URL}).json()
    r = authed.post("/api/reels", json={"text": URL.replace("one", "two")})
    assert r.status_code == 200
    assert r.json() | {"vault_ids": None, "added_to": None} == {
        "id": first["id"], "status": "queued", "duplicate": True, "previous_status": "queued", "retried": False,
        "vault_ids": None, "added_to": None}  # still waiting: NOT a retry (audit: Share said "It failed before")
    assert db_session.scalar(select(func.count()).select_from(Reel)) == 1


def test_profile_share_follows_creator(authed):
    r = authed.post("/api/reels", json={"text": "https://www.instagram.com/some.creator/"})
    assert r.status_code == 200 and r.json()["followed_creator"]["handle"] == "some.creator"


def test_garbage_rejected(authed):
    r = authed.post("/api/reels", json={"text": "hello"})
    assert r.status_code == 422 and "link or an image" in r.json()["detail"]


def test_web_link_accepted(authed, db_session):
    r = authed.post("/api/reels", json={"text": "https://example.com/post"})
    assert r.status_code == 201
    assert db_session.get(Reel, r.json()["id"]).kind == "web"


PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


def test_upload_image_creates_item_and_dedupes(authed, db_session, owner_id):
    r = authed.post("/api/reels/upload", files={"file": ("shot.png", PNG, "image/png")}, data={"note": "pricing idea"})
    assert r.status_code == 201 and r.json()["duplicate"] is False
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "image" and item.source_key.startswith("img:") and item.url is None
    assert item.images and item.images[0].endswith(".png") and item.note_of(owner_id) == "pricing idea"
    again = authed.post("/api/reels/upload", files={"file": ("other-name.png", PNG, "image/png")})
    assert again.status_code == 200 and again.json()["id"] == item.id


def test_upload_rejects_non_image(authed):
    r = authed.post("/api/reels/upload", files={"file": ("a.bin", b"\x00\x01\x02junk" * 20, "application/octet-stream")})
    assert r.status_code == 415 and "isn't something Scrollback can read" in r.json()["detail"]


def test_upload_trusts_the_bytes_not_the_claimed_type(authed, db_session):
    # junk that claims to be a PNG is refused before any item (or AI call) is made
    r = authed.post("/api/reels/upload", files={"file": ("fake.png", b"not really a png at all" * 20, "image/png")})
    assert r.status_code == 415
    # a real PNG sent as application/octet-stream (curl, some Android share targets) is accepted
    r = authed.post("/api/reels/upload", files={"file": ("blob", PNG, "application/octet-stream")})
    assert r.status_code == 201
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "image" and item.images[0].endswith(".png")


def test_upload_rejects_a_truncated_image(authed):
    r = authed.post("/api/reels/upload", files={"file": ("cut.png", PNG[:40], "image/png")})
    assert r.status_code == 415 and "damaged" in r.json()["detail"]
