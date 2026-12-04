import pytest

from app.models import Reel
from app.pipeline.transcribe import MlxWhisperTranscriber, Transcript, transcribe_step
from app.storage import Storage
from tests.fakes import FakeTranscriber, make_video
from app.pipeline import media


def _reel(s, tmp_path, audio=True):
    st = Storage(tmp_path)
    r = Reel(source_key="T1", url="u")
    s.add(r); s.flush()
    if audio:
        v = make_video(tmp_path / "v.mp4")
        media.extract_audio(v, st.reel_dir(r.id) / "audio.wav")
    return r, st


def test_hindi_transcript_stores_both(db_session, tmp_path):
    r, st = _reel(db_session, tmp_path)
    transcribe_step(db_session, r, st, FakeTranscriber())
    assert (r.transcript_original, r.transcript_lang, r.transcript_en) == (
        "yeh loss aversion hai", "hi", "this is loss aversion")


def test_no_audio_gives_empty_transcript(db_session, tmp_path):
    r, st = _reel(db_session, tmp_path, audio=False)
    fake = FakeTranscriber()
    transcribe_step(db_session, r, st, fake)
    assert fake.calls == 0
    assert (r.transcript_original, r.transcript_lang, r.transcript_en) == ("", None, "")


class _Speech:
    def speech(self, wav):
        import numpy as np
        return np.zeros(16000 * 5, dtype=np.float32), [(0.5, 4.0)]


def _seg(text):
    return [{"start": 0.5, "end": 4.0, "text": text, "avg_logprob": -0.2, "no_speech_prob": 0.01}]


@pytest.mark.mlx
def test_mlx_english_copies_text(monkeypatch, tmp_path):
    import mlx_whisper

    monkeypatch.setattr(mlx_whisper, "transcribe", lambda *a, **k: {"text": " Hello there ", "language": "en", "segments": _seg(" Hello there ")})
    t = MlxWhisperTranscriber("m", cleaner=_Speech()).transcribe(tmp_path / "a.wav")
    assert (t.text, t.language, t.text_en) == ("Hello there", "en", "Hello there")


@pytest.mark.mlx
def test_mlx_hindi_leaves_english_for_claude(monkeypatch, tmp_path):
    import mlx_whisper

    seen = {}
    monkeypatch.setattr(mlx_whisper, "transcribe", lambda path, **k: seen.update(k) or {"text": "नमस्ते", "language": "hi", "segments": _seg("नमस्ते")})
    t = MlxWhisperTranscriber("m", cleaner=_Speech()).transcribe(tmp_path / "a.wav")
    assert (t.text, t.language, t.text_en) == ("नमस्ते", "hi", "")
    assert seen["path_or_hf_repo"] == "m" and seen["task"] == "transcribe"


@pytest.mark.slow
@pytest.mark.mlx
def test_real_mlx_whisper_tiny_runs(tmp_path):
    v = make_video(tmp_path / "v.mp4", seconds=3)
    wav = media.extract_audio(v, tmp_path / "a.wav")
    result = MlxWhisperTranscriber("mlx-community/whisper-tiny").transcribe(wav)
    assert isinstance(result, Transcript)
