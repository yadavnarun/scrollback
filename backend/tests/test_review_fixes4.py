"""Regression tests for the quality/features batch review."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from sqlalchemy import select, text

from app.models import Creator, MetricsSnapshot, Reel


# ---- critical: windowed vocal separation ----
def test_separation_runs_in_windows_and_keeps_length():
    from app.pipeline.transcribe import separate_in_windows
    calls = []

    def sep(chunk):  # chunk: (2, n) -> vocals (n,)
        calls.append(chunk.shape[1])
        return chunk.mean(0)
    sr = 100
    audio = np.random.rand(2, sr * 1250).astype(np.float32)  # 1250 "seconds"
    out = separate_in_windows(audio, sr, window_s=300, separate=sep)
    assert out.shape == (sr * 1250,) and max(calls) <= sr * 300 and len(calls) == 5
    assert np.allclose(out, audio.mean(0))


# ---- important 2: no baseline on empty listing; lister raises when everything fails ----
class L:
    def __init__(self, entries): self.entries = entries
    def list_recent(self, c): return self.entries


def test_empty_first_poll_does_not_set_baseline(db_session):
    from app.creators import poll_creator
    c = Creator(platform="youtube", handle="e", followed=True); db_session.add(c); db_session.flush()
    poll_creator(db_session, c, L([]))
    assert c.seen_ids is None
    created = poll_creator(db_session, c, L([{"id": "v1", "url": "https://www.youtube.com/watch?v=v1", "title": "t"}]))
    assert created == [] and c.seen_ids == ["v1"]  # this poll is the baseline


def test_youtube_lister_raises_when_all_tabs_fail(monkeypatch):
    import yt_dlp

    from app.creators import YouTubeLister

    class Boom:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, *a, **k): raise yt_dlp.utils.DownloadError("network")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Boom)
    with pytest.raises(Exception):
        YouTubeLister().list_recent(Creator(platform="youtube", handle="x"))


# ---- important 3: latest non-null per metric ----
def test_latest_metrics_per_field(db_session):
    from app.creators import _latest_views
    r = Reel(source_key="M1", url="u", status="ready"); db_session.add(r); db_session.flush()
    now = datetime.now(timezone.utc)
    db_session.add(MetricsSnapshot(reel_id=r.id, views=1000, likes=10, captured_at=now - timedelta(days=2)))
    db_session.add(MetricsSnapshot(reel_id=r.id, views=None, likes=50, captured_at=now)); db_session.flush()
    assert _latest_views(db_session, r.id) == {"views": 1000, "likes": 50, "comments": None}


def test_top_performers_fall_back_to_likes(authed, db_session):
    c = Creator(platform="instagram", handle="ig1"); db_session.add(c); db_session.flush()
    for i, likes in enumerate([5, 500]):
        r = Reel(source_key=f"ig:t{i}", url="u", status="ready", creator_id=c.id, title=f"P{i}"); db_session.add(r); db_session.flush()
        db_session.add(MetricsSnapshot(reel_id=r.id, likes=likes))
    db_session.flush()
    assert authed.get(f"/api/creators/{c.id}").json()["top"][0]["title"] == "P1"


def test_poll_snapshots_only_when_changed(db_session):
    from app.creators import poll_creator
    c = Creator(platform="youtube", handle="s", followed=True, seen_ids=["x1"]); db_session.add(c); db_session.flush()
    r = Reel(source_key="yt:x1", url="u", status="ready", creator_id=c.id); db_session.add(r); db_session.flush()
    e = [{"id": "x1", "url": "u", "title": "t", "view_count": 10}]
    poll_creator(db_session, c, L(e)); poll_creator(db_session, c, L(e))
    assert len(db_session.scalars(select(MetricsSnapshot).where(MetricsSnapshot.reel_id == r.id)).all()) == 1


# ---- important 4: channel URLs resolve to the canonical handle; polled reels keep their creator ----
def test_follow_resolves_channel_handle(authed, db_session, monkeypatch):
    from app.api import reels as reels_api
    monkeypatch.setattr(reels_api, "resolve_youtube_handle", lambda url: "natgeo")
    body = authed.post("/api/reels", json={"text": "https://www.youtube.com/channel/UCpVm7bg6pXKo1Pr6k5kxG9A"}).json()
    assert body["followed_creator"]["handle"] == "natgeo"


def test_fetch_keeps_existing_creator(db_session, tmp_path):
    from app.pipeline.fetch import DownloadResult, fetch_step
    from app.storage import Storage
    c = Creator(platform="youtube", handle="followed"); db_session.add(c); db_session.flush()
    r = Reel(kind="youtube", source_key="yt:k", url="u", creator_id=c.id); db_session.add(r); db_session.flush()

    class F:
        def download(self, *a): return DownloadResult(video_path=None, uploader_handle="otherhandle")
    fetch_step(db_session, r, Storage(tmp_path), F())
    assert r.creator_id == c.id


# ---- important 5: re-embedding loops until done ----
def test_reindex_all_loops_batches(db_session):
    from app.models import Chunk
    from app.pipeline.index import index_step, reindex_all_missing
    from tests.fakes import FakeEmbedder
    emb = FakeEmbedder()
    for i in range(5):
        r = Reel(source_key=f"RI{i}", url="u", status="ready", title="t", summary="s"); db_session.add(r); db_session.flush()
        index_step(db_session, r, emb)
    db_session.query(Chunk).update({Chunk.embedding: None}); db_session.flush()
    beats = []
    assert reindex_all_missing(db_session, emb, batch=2, on_batch=lambda: beats.append(1)) == 5
    assert len(beats) == 3 and db_session.query(Chunk).filter(Chunk.embedding.is_(None)).count() == 0


# ---- important 6: Hinglish detection precision ----
@pytest.mark.parametrize("q", ["docker log", "chrome tab groups", "se asia travel", "mai tai recipe", "jab tool"])
def test_english_not_hinglish(q):
    from app.search_query import is_romanized_hindi
    assert is_romanized_hindi(q) is False


# ---- minors ----
def test_captions_flag_cleared_when_refetch_has_none(db_session, tmp_path):
    from app.pipeline.fetch import DownloadResult, fetch_step
    from app.storage import Storage
    r = Reel(kind="youtube", source_key="yt:cc", url="u", features={"captions": "manual"}); db_session.add(r); db_session.flush()

    class F:
        def download(self, *a): return DownloadResult(video_path=None)
    fetch_step(db_session, r, Storage(tmp_path), F())
    assert "captions" not in (r.features or {})


def test_low_confidence_speech_kept_when_clearly_speech():
    from app.pipeline.transcribe import clean_segments
    segs = [{"start": 0, "end": 3, "text": "कुछ हिंदी बातें यहाँ", "avg_logprob": -1.3, "no_speech_prob": 0.05}]
    assert clean_segments(segs)[0]["text"] == "कुछ हिंदी बातें यहाँ"


def test_prompt_times_in_seconds():
    from app.pipeline.understand import build_prompt
    p = build_prompt(frame_names=[], transcript="x", transcript_en="", caption=None, note=None, screen_text="",
                     existing_topics=[], segments=[{"start": 4510.4, "end": 4512, "text": "late point"}])
    assert "[4510s] late point" in p


def test_gate_backfills_after_dropping(db_session):
    from app.pipeline.index import index_step
    from app.models import Insight
    from app.search import hybrid_search
    from tests.fakes import FakeEmbedder

    class DropOdd:
        def score(self, q, texts): return [5.0 if "keep" in t else -10.0 for t in texts]
    emb = FakeEmbedder(synonyms={"alpha": "x", "keep": "x", "drop": "x"})
    for i in range(4):
        word = "keep" if i % 2 else "drop"
        r = Reel(source_key=f"GB{i}", url="u", status="ready", title=word, summary=f"{word} {word}")
        r.insights = [Insight(position=0, text=f"{word} point", importance="core")]  # has substance
        db_session.add(r); db_session.flush()
        index_step(db_session, r, emb)
    # every item has the same fake vector, which the approximate (HNSW) index may return only part of: search exactly
    db_session.execute(text("SET LOCAL enable_indexscan = off"))
    hits = hybrid_search(db_session, emb, "alpha", limit=2, reranker=DropOdd())
    assert len(hits) == 2
