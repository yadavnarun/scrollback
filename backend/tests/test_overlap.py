"""Notes first, side by side: frames/OCR run on the side lane while Whisper runs on the job thread, and the edit
analysis (craft) runs while the notes are written. pipeline.overlap: false = one step at a time."""
import threading

import pytest

from app.config import get_settings
from app.models import Reel
from app.pipeline.craft import CraftAnalysis
from app.pipeline.steps import process_reel
from tests.fakes import FakeAnalyzer, FakeShotDetector, FakeTranscriber, make_deps

WAIT = 5  # seconds a fake waits for the other side before concluding they didn't overlap


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    path = tmp_path / "scrollback.yaml"
    monkeypatch.setenv("SCROLLBACK_CONFIG", str(path))
    get_settings.cache_clear()

    def write(text):
        path.write_text(text)
        get_settings.cache_clear()
    yield write
    get_settings.cache_clear()


class Shots(FakeShotDetector):
    def __init__(self):
        super().__init__()
        self.started, self.thread = threading.Event(), None

    def detect(self, video):
        self.thread = threading.current_thread().name
        self.started.set()
        return super().detect(video)


class Whisper(FakeTranscriber):
    """Waits (a little) for shot detection to start: it only can if visual runs alongside."""

    def __init__(self, shots: Shots):
        super().__init__()
        self.shots, self.overlapped, self.thread = shots, None, None

    def transcribe(self, wav):
        self.thread = threading.current_thread().name
        self.overlapped = self.shots.started.wait(WAIT if self.overlapped is None else 0)
        return super().transcribe(wav)


class Craft:
    def __init__(self):
        self.started, self.thread, self.calls = threading.Event(), None, 0

    def analyze(self, **kw):
        self.calls += 1
        self.thread = threading.current_thread().name
        self.started.set()
        return CraftAnalysis(how_its_made="Two hard cuts.", pacing="fast", difficulty="easy", style_tags=[],
                             techniques=[])


class Notes(FakeAnalyzer):
    """Waits for the craft analysis to start: it only can if craft runs while the notes are written."""

    def __init__(self, craft: Craft, **kw):
        super().__init__(**kw)
        self.craft, self.overlapped = craft, None

    def analyze(self, **kwargs):
        self.overlapped = self.craft.started.wait(WAIT)
        return super().analyze(**kwargs)


def _reel(s, code):
    r = Reel(source_key=code, url=f"https://www.instagram.com/reel/{code}/", status="queued", current_step="fetch")
    s.add(r); s.flush()
    return r


def _deps(tmp_path, **over):
    shots, craft = Shots(), Craft()
    deps = make_deps(tmp_path, shots=shots, transcriber=Whisper(shots), craft=craft,
                     analyzer=over.pop("analyzer", None) or Notes(craft), **over)
    return deps


def test_visual_runs_alongside_whisper_and_craft_alongside_the_notes(db_session, tmp_path, cfg):
    cfg("")
    r = _reel(db_session, "OV1")
    deps = _deps(tmp_path)
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and r.error is None
    assert deps.transcriber.overlapped and deps.analyzer.overlapped
    main = threading.current_thread().name
    assert deps.transcriber.thread == main  # MLX Whisper stays on the job thread
    assert deps.shots.thread.startswith("reel-side") and deps.craft.thread.startswith("reel-side")
    # everything still lands on the item
    assert r.screen_text and r.frames_dir and r.features["shot_count"] == 1
    assert r.transcript_original and r.summary and r.features["craft"]["how_its_made"] == "Two hard cuts."
    assert r.features["craft_key"]


def test_overlap_off_runs_one_step_at_a_time(db_session, tmp_path, cfg):
    cfg("pipeline:\n  overlap: false\n")
    r = _reel(db_session, "OV2")
    deps = _deps(tmp_path)
    deps.transcriber.overlapped = False  # don't wait: nothing runs alongside
    deps.analyzer.craft.started.set()    # (nor here)
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    main = threading.current_thread().name
    assert r.status == "ready"
    assert deps.shots.thread == main and deps.craft.thread == main and deps.transcriber.thread == main


def test_notes_failing_waits_for_the_side_lane_and_fails_at_understand(db_session, tmp_path, cfg):
    cfg("")
    r = _reel(db_session, "OV3")
    craft = Craft()
    shots = Shots()
    deps = make_deps(tmp_path, shots=shots, transcriber=Whisper(shots), craft=craft,
                     analyzer=FakeAnalyzer(error=RuntimeError("model down")))
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "failed" and r.current_step == "understand"
    assert craft.calls == 1  # started alongside; finished before the job returned, its result dropped
    assert "craft" not in (r.features or {})


def test_reprocessing_the_notes_reuses_the_edit_analysis(db_session, tmp_path, cfg):
    cfg("")
    r = _reel(db_session, "OV4")
    deps = _deps(tmp_path)
    process_reel(db_session, r.id, deps)
    assert deps.craft.calls == 1
    r.status, r.current_step = "queued", "understand"  # what reprocess_all does
    db_session.flush()
    deps.analyzer.craft.started.set()
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "ready" and deps.craft.calls == 1  # same video and words: no second craft call
    from app.pipeline.steps import retry_reel

    retry_reel(db_session, r.id, from_step="craft")  # asked to redo the edit analysis itself: it runs
    process_reel(db_session, r.id, deps)
    assert deps.craft.calls == 2


def test_visual_failure_on_the_side_lane_fails_the_item_at_visual(db_session, tmp_path, cfg):
    cfg("")
    r = _reel(db_session, "OV5")

    class Broken(Shots):
        def detect(self, video):
            super().detect(video)
            raise RuntimeError("TransNet exploded")
    shots = Broken()
    deps = make_deps(tmp_path, shots=shots, transcriber=Whisper(shots))
    process_reel(db_session, r.id, deps)
    db_session.refresh(r)
    assert r.status == "failed" and r.current_step == "visual" and "TransNet exploded" in r.error_detail
