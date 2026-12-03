from sqlalchemy import select

from app.models import Reel
from app.pipeline.steps import process_reel
from tests.fakes import make_deps, make_video


def test_upload_screen_recording_creates_video_item(authed, db_session, tmp_path):
    v = make_video(tmp_path / "rec.mp4", seconds=3)
    r = authed.post("/api/reels/upload", files={"file": ("Screen_Recording.mp4", v.read_bytes(), "video/mp4")},
                    data={"note": "reel wouldn't download https://www.instagram.com/reel/ABC/"})
    assert r.status_code == 201, r.text
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "video" and item.video_path.endswith(".mp4") and item.source_key.startswith("vid:")
    assert item.url == "https://www.instagram.com/reel/ABC/"  # original link kept for "Open"
    again = authed.post("/api/reels/upload", files={"file": ("x.mp4", v.read_bytes(), "video/mp4")})
    assert again.status_code == 200 and again.json()["duplicate"] is True


def test_uploaded_video_runs_full_pipeline(db_session, tmp_path):
    deps = make_deps(tmp_path)
    r = Reel(kind="video", source_key="vid:x", status="queued", current_step="fetch"); db_session.add(r); db_session.flush()
    v = make_video(deps.storage.reel_dir(r.id) / "upload.mp4", seconds=4)
    r.video_path = deps.storage.relative(v); db_session.flush()
    process_reel(db_session, r.id, deps)
    assert r.status == "ready" and r.thumb_path and r.frames_dir and r.video_path.endswith("video.mp4")
    assert deps.transcriber.calls == 1


def test_upload_rejects_other_types(authed):
    assert authed.post("/api/reels/upload", files={"file": ("a.pdf", b"%PDF-1.4 " * 40, "application/pdf")}).status_code == 415


def test_video_sent_as_octet_stream_is_accepted(authed, db_session, tmp_path):
    v = make_video(tmp_path / "rec.mp4", seconds=2)
    r = authed.post("/api/reels/upload", files={"file": ("rec.mp4", v.read_bytes(), "application/octet-stream")})
    assert r.status_code == 201, r.text
    assert db_session.get(Reel, r.json()["id"]).kind == "video"


def test_video_posing_as_png_becomes_a_video_item(authed, db_session, tmp_path):
    v = make_video(tmp_path / "rec.mp4", seconds=2)
    r = authed.post("/api/reels/upload", files={"file": ("fake.png", v.read_bytes(), "image/png")})
    assert r.status_code == 201
    item = db_session.get(Reel, r.json()["id"])
    assert item.kind == "video" and item.video_path.endswith(".mp4") and not item.images
