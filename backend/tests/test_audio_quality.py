import numpy as np
import pytest

from app.pipeline.transcribe import (AudioCleaner, Transcript, clean_segments, merge_regions,
                                     MlxWhisperTranscriber, SpeechRegionTranscriber)


def test_merge_regions_pads_and_joins_close_gaps():
    regions = [(1.0, 2.0), (2.5, 3.0), (6.0, 7.0)]
    assert merge_regions(regions, pad=0.3, join_gap=0.8, duration=10) == [(0.7, 3.3), (5.7, 7.3)]


def test_merge_regions_clamps_to_duration():
    assert merge_regions([(0.1, 9.9)], pad=0.3, join_gap=0.8, duration=10) == [(0.0, 10.0)]


def test_clean_segments_drops_loops_and_low_confidence():
    segs = [
        {"start": 0, "end": 2, "text": "Here is the secret.", "avg_logprob": -0.2, "no_speech_prob": 0.01},
        {"start": 2, "end": 3, "text": "We're here.", "avg_logprob": -0.3, "no_speech_prob": 0.1},
        {"start": 3, "end": 4, "text": "We're here.", "avg_logprob": -0.3, "no_speech_prob": 0.1},
        {"start": 4, "end": 5, "text": "We're here.", "avg_logprob": -0.3, "no_speech_prob": 0.1},
        {"start": 5, "end": 6, "text": "RAN For The RAN For The RAN For The RAN For The", "avg_logprob": -0.4, "no_speech_prob": 0.1},
        {"start": 6, "end": 7, "text": "mumble", "avg_logprob": -1.5, "no_speech_prob": 0.7},
        {"start": 7, "end": 8, "text": "Open with the payoff.", "avg_logprob": -0.25, "no_speech_prob": 0.02},
    ]
    out = clean_segments(segs)
    assert [s["text"] for s in out] == ["Here is the secret.", "We're here.", "Open with the payoff."]


class FakeCleaner:
    def __init__(self, regions): self.regions = regions
    def speech(self, wav):
        return np.zeros(16000 * 10, dtype=np.float32), self.regions


class StubEngine(SpeechRegionTranscriber):
    """Any engine: the shared region / hallucination logic lives in SpeechRegionTranscriber."""
    def __init__(self, segments, language="en", cleaner=None):
        super().__init__(cleaner)
        self.segments, self.lang, self.calls = segments, language, []

    def _recognise(self, audio, clips):
        self.calls.append(clips)
        return self.segments, self.lang


def test_music_only_gives_empty_transcript_without_whisper(tmp_path):
    engine = StubEngine([{"start": 0, "end": 1, "text": "x"}], cleaner=FakeCleaner([(1.0, 1.4)]))
    t = engine.transcribe(tmp_path / "a.wav")
    assert t == Transcript(text="", language=None, text_en="", segments=[], speech_seconds=pytest.approx(0.4))
    assert engine.calls == []


@pytest.mark.mlx
def test_speech_transcribed_only_in_regions_with_segments(monkeypatch, tmp_path):
    import mlx_whisper
    seen = {}

    def fake(audio, **k):
        seen.update(k)
        return {"text": " Open with the payoff.", "language": "en",
                "segments": [{"start": 1.0, "end": 2.5, "text": " Open with the payoff.", "avg_logprob": -0.2, "no_speech_prob": 0.01}]}
    monkeypatch.setattr(mlx_whisper, "transcribe", fake)
    t = MlxWhisperTranscriber("m", cleaner=FakeCleaner([(1.0, 4.0)])).transcribe(tmp_path / "a.wav")
    assert t.text == "Open with the payoff." and t.text_en == t.text and t.language == "en"
    assert t.segments == [{"start": 1.0, "end": 2.5, "text": "Open with the payoff."}]
    assert seen["clip_timestamps"] == "0.70,4.30"
    assert "hallucination_silence_threshold" not in seen  # it drops real speech at the start of clips
    assert seen["temperature"] == (0.0, 0.2)  # one temperature retry, not Whisper's default five


def test_stock_phrase_from_short_vocals_is_dropped(tmp_path):
    segs = [{"start": 3.0, "end": 4.5, "text": " Thank you.", "avg_logprob": -0.5, "no_speech_prob": 0.2}]
    t = StubEngine(segs, cleaner=FakeCleaner([(3.0, 4.7)])).transcribe(tmp_path / "a.wav")
    assert t.text == "" and t.segments == [] and t.language is None


def test_stock_phrase_kept_inside_real_speech(tmp_path):
    segs = [{"start": 0, "end": 5, "text": " Today we talk about hooks and retention.", "avg_logprob": -0.2, "no_speech_prob": 0.01},
            {"start": 5, "end": 6, "text": " Thank you.", "avg_logprob": -0.2, "no_speech_prob": 0.01}]
    t = StubEngine(segs, cleaner=FakeCleaner([(0.0, 6.0)])).transcribe(tmp_path / "a.wav")
    assert t.text.endswith("Thank you.")


def test_reprocess_all_from_media(authed, db_session):
    from app.models import Reel
    r = Reel(source_key="RA", url="u", status="ready", video_path="reels/1/video.mp4"); db_session.add(r)
    t = Reel(source_key="RT", url="u", status="ready", kind="web"); db_session.add(t); db_session.flush()
    assert authed.post("/api/reels/reprocess-all?from_step=media").json() == {"queued": 2}
    db_session.refresh(r); db_session.refresh(t)
    assert r.current_step == "media" and t.current_step == "media"
    assert authed.post("/api/reels/reprocess-all?from_step=bogus").status_code == 422
