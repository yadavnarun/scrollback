"""Regression tests for the final-review findings."""
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app import jobs
from app.models import Job, Reel, Topic
from app.pipeline.fetch import DownloadBlocked
from app.pipeline.steps import blocked_message, process_reel, reprocess_all, retry_reel
from tests.fakes import FakeAnalyzer, FakeDownloader, FakeTranscriber, make_deps, set_job_state


@pytest.fixture
def committed(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    with factory() as s:
        s.execute(delete(Job)); s.execute(delete(Reel)); s.execute(delete(Topic))
        from app.models import Creator

        s.execute(delete(Creator)); s.commit()


# --- Important 1: note added while processing is used ---
def test_note_added_mid_processing_reaches_understanding(committed, tmp_path):
    with committed() as s:
        r = Reel(source_key="ig:N1", url="https://www.instagram.com/reel/N1/", status="queued", current_step="fetch")
        s.add(r); s.commit(); rid = r.id

    class LateNoteTranscriber(FakeTranscriber):
        def transcribe(self, wav):
            from app.models import UserNote
            from app.vaults import instance_owner_id

            with committed() as other:
                other.add(UserNote(user_id=instance_owner_id(other), reel_id=rid, note="late note"))
                other.commit()
            return super().transcribe(wav)

    deps = make_deps(tmp_path, transcriber=LateNoteTranscriber())
    with committed() as s:
        process_reel(s, rid, deps)
    assert deps.analyzer.last_kwargs["note"] == "late note"


def test_enqueue_while_running_creates_pending_job(db_session):
    r = Reel(source_key="ig:E1", url="u"); db_session.add(r); db_session.flush()
    running = jobs.enqueue(db_session, r.id)
    set_job_state(db_session, running.id, "running")
    again = jobs.enqueue(db_session, r.id)
    assert again.id != running.id and again.status == "pending"


# --- Important 2: reprocess while a job runs is not lost ---
def test_reprocess_with_running_job_queues_new_job(db_session):
    r = Reel(source_key="ig:R1", url="u", status="ready"); db_session.add(r); db_session.flush()
    j = jobs.enqueue(db_session, r.id); set_job_state(db_session, j.id, "running")
    reprocess_all(db_session)
    pending = db_session.scalars(select(Job).where(Job.reel_id == r.id, Job.status == "pending")).all()
    assert len(pending) == 1


def test_ready_item_with_no_step_is_not_reprocessed_from_scratch(db_session, tmp_path):
    r = Reel(source_key="ig:R2", url="u", status="ready", current_step=None, title="kept")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path)
    process_reel(db_session, r.id, deps)
    assert deps.fetchers["instagram"].calls == 0 and r.title == "kept"


# (job retry cap after repeated worker crashes: see tests/test_jobs.py::test_job_crashing_repeatedly_fails_the_item)


# --- worker heartbeat ---
def test_stats_reports_worker_liveness(authed, tmp_path):
    from app.config import get_settings

    hb = get_settings().data_dir / "worker.heartbeat"
    hb.unlink(missing_ok=True)
    assert authed.get("/api/stats").json()["worker_alive"] is False
    jobs.beat(get_settings().data_dir)
    assert authed.get("/api/stats").json()["worker_alive"] is True
    old = time.time() - 600
    os.utime(hb, (old, old))
    assert authed.get("/api/stats").json()["worker_alive"] is False


# --- source-specific blocked message ---
def test_blocked_message_names_the_source(db_session, tmp_path):
    r = Reel(kind="youtube", source_key="yt:x", url="https://www.youtube.com/watch?v=x", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, fetchers={"youtube": FakeDownloader(error=DownloadBlocked("HTTP Error 403"))})
    process_reel(db_session, r.id, deps)
    assert r.error == blocked_message("youtube") and "Instagram" not in r.error and "YouTube" in r.error
    assert "cookies" in blocked_message("instagram")


# --- re-sharing a failed item retries it ---
def test_resharing_failed_item_retries(authed, db_session):
    r = Reel(kind="instagram", source_key="ig:F9", url="https://www.instagram.com/reel/F9/", status="failed",
             current_step="fetch", error="boom")
    db_session.add(r); db_session.flush()
    res = authed.post("/api/reels", json={"text": "https://www.instagram.com/reel/F9/"}).json()
    assert res["duplicate"] is True and res["status"] == "queued"
    assert db_session.scalar(select(Job).where(Job.reel_id == r.id, Job.status == "pending")) is not None


# --- manual topics survive reprocessing; features merged ---
def test_manual_topics_survive_understanding(authed, db_session, tmp_path):
    from app.pipeline.understand import understand_step
    from app.storage import Storage

    mine = Topic(name="My Shelf"); db_session.add(mine); db_session.flush()
    r = Reel(source_key="ig:M1", url="u", status="ready", features={"shot_count": 4}); db_session.add(r); db_session.flush()
    authed.patch(f"/api/reels/{r.id}", json={"topic_ids": [mine.id]})
    db_session.refresh(r)
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer())
    assert [t.name for t in r.topics] == ["My Shelf"]
    assert r.features["shot_count"] == 4 and r.features["hook"]


# --- audio cleanup and media re-run safety ---
def test_audio_deleted_after_transcription(db_session, tmp_path):
    r = Reel(source_key="ig:A1", url="u", status="queued", current_step="fetch"); db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path)
    process_reel(db_session, r.id, deps)
    assert r.status == "ready" and not (deps.storage.reel_dir(r.id) / "audio.wav").exists()


def test_media_rerun_uses_transcoded_video_when_original_gone(db_session, tmp_path):
    from app.pipeline.media import media_step
    from tests.fakes import make_video

    deps = make_deps(tmp_path)
    r = Reel(source_key="ig:A2", url="u"); db_session.add(r); db_session.flush()
    d = deps.storage.reel_dir(r.id)
    make_video(d / "video.mp4")
    r.video_path = deps.storage.relative(d / "original.mp4")  # stale pointer: crash after delete, before commit
    media_step(db_session, r, deps.storage)
    assert r.video_path.endswith("video.mp4") and r.thumb_path


# --- default access code refused ---
def test_default_token_refused(monkeypatch):
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("APP_TOKEN", "change-me")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="APP_TOKEN"):
            create_app()
    finally:
        monkeypatch.setenv("APP_TOKEN", "test-token")
        get_settings.cache_clear()


def test_create_app_refuses_default_session_secret(monkeypatch):
    """The default secret is public, so a cookie signed with it could be forged into an owner session."""
    from app.config import get_settings
    from app.main import create_app

    for value in ("change-me-too", ""):
        monkeypatch.setenv("SESSION_SECRET", value)
        get_settings.cache_clear()
        try:
            with pytest.raises(RuntimeError, match="SESSION_SECRET"):
                create_app()
        finally:
            monkeypatch.setenv("SESSION_SECRET", "test-secret")
            get_settings.cache_clear()


# --- download size cap ---
def test_web_fetch_rejects_huge_download_before_reading(tmp_path):
    from app.pipeline.fetch import DownloadFailed
    from app.pipeline.fetchers import WebFetcher

    def handler(req):
        return httpx.Response(200, headers={"content-type": "text/html", "content-length": str(10**10)},
                              stream=httpx.ByteStream(b"x"))
    http = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(DownloadFailed, match="too large"):
        WebFetcher(http).download("https://example.com/huge", tmp_path, None)


def test_web_fetch_handles_gzip_pages(tmp_path):
    import gzip

    from app.pipeline.fetchers import WebFetcher
    from tests.test_fetchers import ARTICLE

    def handler(req):
        return httpx.Response(200, headers={"content-type": "text/html", "content-encoding": "gzip"},
                              content=gzip.compress(ARTICLE.encode()))
    r = WebFetcher(httpx.Client(transport=httpx.MockTransport(handler))).download("https://example.com/rome", tmp_path, None)
    assert "Antonine Plague" in r.body_text
