from sqlalchemy import select

from app.models import Chunk, Job, Reel
from app.pipeline.fetch import DownloadBlocked
from app.pipeline.steps import (AI_MESSAGE, BLOCKED_MESSAGE, STEP_ORDER, blocked_message, process_reel, reprocess_all,
                                retry_reel)
from tests.fakes import FakeAnalyzer, FakeDownloader, FakeOcr, FakeTextFetcher, make_deps


def _reel(s, code="P1"):
    r = Reel(source_key=code, url=f"https://www.instagram.com/reel/{code}/", status="queued", current_step="fetch")
    s.add(r); s.flush()
    return r


def test_step_order():
    # notes first: understand right after the transcript + frames; craft (slowest) after them
    assert STEP_ORDER == ["fetch", "media", "transcribe", "visual", "understand", "verify", "craft", "index"]


def test_full_pipeline_with_fakes(db_session, tmp_path):
    r = _reel(db_session)
    process_reel(db_session, r.id, make_deps(tmp_path))
    db_session.refresh(r)
    assert r.status == "ready" and r.current_step is None and r.processed_at and r.error is None
    assert r.title and [t.name for t in r.topics] == ["psychology"] and len(r.insights) == 2
    assert r.transcript_en == "this is loss aversion"
    assert db_session.scalar(select(Chunk).where(Chunk.reel_id == r.id)) is not None


def test_failure_then_retry_resumes_at_failed_step(db_session, tmp_path):
    r = _reel(db_session)
    deps = make_deps(tmp_path, analyzer=FakeAnalyzer(error=RuntimeError("claude down")))
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert (r.status, r.current_step) == ("failed", "understand") and "claude down" not in r.error
    assert r.error == AI_MESSAGE and "RuntimeError: claude down" in r.error_detail  # plain words; detail kept
    retry_reel(db_session, r.id)
    assert r.status == "queued"
    assert db_session.scalar(select(Job).where(Job.reel_id == r.id, Job.status == "pending")) is not None
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and deps.fetchers["instagram"].calls == 1 and deps.transcriber.calls == 1


def test_download_blocked_message(db_session, tmp_path):
    r = _reel(db_session)
    process_reel(db_session, r.id, make_deps(tmp_path, downloader=FakeDownloader(error=DownloadBlocked("login required"))))
    db_session.refresh(r)
    assert r.status == "failed" and r.current_step == "fetch" and r.error == blocked_message("instagram", False)
    assert "Add your Instagram cookies" in r.error and "expired" not in r.error  # none were ever uploaded
    assert "login required" in r.error_detail


def test_download_blocked_with_cookies_says_they_expired(db_session, tmp_path):
    r = _reel(db_session)
    deps = make_deps(tmp_path, downloader=FakeDownloader(error=DownloadBlocked("login required")))
    deps.storage.cookies_path.write_text("# cookies")
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.error == BLOCKED_MESSAGE and "expired" in r.error and r.error_code == "ig_login"


def test_failure_message_never_leaks_the_step_prefix_or_os_errors(db_session, tmp_path):
    r = _reel(db_session)
    class Broken:
        def transcribe(self, wav):
            raise OSError("[Errno 2] No such file: /tmp/x.wav")

    deps = make_deps(tmp_path)
    deps.transcriber = Broken()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.error == "Couldn't transcribe this item's audio. Tap Retry."
    assert "Errno 2" in r.error_detail and r.error_detail.startswith("transcribe: OSError")
    retry_reel(db_session, r.id)
    assert r.error is None and r.error_detail is None


def test_no_speech_reel_completes(db_session, tmp_path):
    r = _reel(db_session)
    process_reel(db_session, r.id, make_deps(tmp_path, downloader=FakeDownloader(audio=False)))
    db_session.refresh(r)
    assert r.status == "ready" and r.transcript_original == ""


def test_reprocess_all_requeues_ready_from_understand(db_session, tmp_path):
    r = _reel(db_session)
    process_reel(db_session, r.id, make_deps(tmp_path))
    assert reprocess_all(db_session) == 1
    db_session.refresh(r)
    assert (r.status, r.current_step) == ("queued", "understand")


def _item(s, kind, key, url="https://example.com/rome"):
    r = Reel(kind=kind, source_key=key, url=url, status="queued", current_step="fetch")
    s.add(r); s.flush()
    return r


def test_web_item_pipeline(db_session, tmp_path):
    r = _item(db_session, "web", "web:example.com/rome")
    deps = make_deps(tmp_path, fetchers={"web": FakeTextFetcher(images=1)})
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and r.video_path is None and r.source_title == "Why Rome Fell"
    assert "plague" in r.body_text and len(r.images) == 1 and r.thumb_path
    assert deps.transcriber.calls == 0
    assert "plague" in deps.analyzer.last_kwargs["body_text"] and len(deps.analyzer.last_kwargs["frames"]) == 1
    kinds = {c.kind for c in db_session.scalars(select(Chunk).where(Chunk.reel_id == r.id))}
    assert "body" in kinds
    assert r.creator.platform == "web" and r.creator.handle == "example.com"


def test_image_item_pipeline_ocr(db_session, tmp_path):
    from PIL import Image

    st = make_deps(tmp_path).storage
    r = _item(db_session, "image", "img:abc", url=None)
    p = st.reel_dir(r.id) / "upload.png"
    Image.new("RGB", (300, 600), "white").save(p)
    r.images = [st.relative(p)]
    db_session.flush()
    deps = make_deps(tmp_path, ocr=FakeOcr([["PRICING ANCHORS"]]))
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and r.thumb_path and r.frames_dir
    assert deps.analyzer.last_kwargs["screen_text"] == "PRICING ANCHORS"
    assert len(deps.analyzer.last_kwargs["frames"]) == 1


def test_long_video_drops_video_file(db_session, tmp_path):
    r = _reel(db_session, "LONG1")
    deps = make_deps(tmp_path, downloader=FakeDownloader(), long_video_s=3)
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and r.video_path is None and r.thumb_path
    assert not list(deps.storage.reel_dir(r.id).glob("*.mp4"))


def test_metrics_snapshot_skipped_when_no_metrics(db_session, tmp_path):
    from app.models import MetricsSnapshot

    r = _item(db_session, "web", "web:example.com/x")
    process_reel(db_session, r.id, make_deps(tmp_path))
    assert db_session.scalar(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == r.id)) is None
