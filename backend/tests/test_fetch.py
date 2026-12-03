import pytest
from sqlalchemy import func, select

from app.models import Creator, MetricsSnapshot, Reel
from app.pipeline.fetch import DownloadBlocked, classify_ytdlp_error, fetch_step, DownloadFailed
from app.pipeline.media import media_step
from app.storage import Storage
from tests.fakes import FakeDownloader


def _reel(s, code):
    r = Reel(source_key=code, url=f"https://www.instagram.com/reel/{code}/")
    s.add(r); s.flush()
    return r


def test_fetch_creates_creator_and_snapshot(db_session, tmp_path):
    st = Storage(tmp_path)
    r1, r2 = _reel(db_session, "F1"), _reel(db_session, "F2")
    fetch_step(db_session, r1, st, FakeDownloader())
    fetch_step(db_session, r2, st, FakeDownloader())
    assert r1.creator_id == r2.creator_id
    assert db_session.scalar(select(func.count()).select_from(Creator)) == 1
    snap = db_session.scalar(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == r1.id))
    assert (snap.views, snap.likes, snap.comments) == (1000, 100, 10)
    assert r1.caption.startswith("Caption") and r1.duration_s == 6.0 and r1.raw_meta == {"id": "x"}
    assert (st.root / r1.video_path).exists()


def test_media_step_transcodes_and_removes_original(db_session, tmp_path):
    st = Storage(tmp_path)
    r = _reel(db_session, "M1")
    fetch_step(db_session, r, st, FakeDownloader())
    original = st.root / r.video_path
    media_step(db_session, r, st)
    assert not original.exists()
    assert (st.root / r.video_path).exists() and (st.root / r.thumb_path).exists()
    assert (st.reel_dir(r.id) / "audio.wav").exists()


def test_blocked_propagates(db_session, tmp_path):
    r = _reel(db_session, "B1")
    with pytest.raises(DownloadBlocked):
        fetch_step(db_session, r, Storage(tmp_path), FakeDownloader(error=DownloadBlocked("login required")))


@pytest.mark.parametrize("msg,cls", [
    ("ERROR: [Instagram] X: Requested content is not available, rate-limit reached or login required", DownloadBlocked),
    ("HTTP Error 401: Unauthorized", DownloadBlocked),
    ("Use --cookies-from-browser or --cookies for the authentication", DownloadBlocked),
    ("ERROR: Unable to download webpage: timed out", DownloadFailed),
    ("There is no video in this post", DownloadFailed),
])
def test_classify_errors(msg, cls):
    err = classify_ytdlp_error(msg)
    assert type(err) is cls


from app.pipeline.fetch import pick_handle  # noqa: E402


def test_instagram_handle_is_username_not_numeric_id():
    info = {"extractor_key": "Instagram", "uploader_id": "787132", "channel": "natgeo", "uploader": "National Geographic"}
    assert pick_handle(info) == "natgeo"


def test_youtube_handle_strips_at():
    info = {"extractor_key": "Youtube", "uploader_id": "@jawed", "channel": "jawed", "uploader": "jawed"}
    assert pick_handle(info) == "jawed"


def test_handle_never_numeric_only():
    assert pick_handle({"extractor_key": "Instagram", "uploader_id": "787132"}) is None
