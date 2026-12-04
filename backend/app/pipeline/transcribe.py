import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import Reel
from app.storage import Storage


@dataclass
class Transcript:
    text: str
    language: str | None
    text_en: str
    segments: list = field(default_factory=list)  # [{start, end, text}] in seconds
    speech_seconds: float = 0.0


class Transcriber(Protocol):
    def transcribe(self, wav: Path) -> Transcript: ...


MIN_SPEECH_S = 1.5  # less than this (after removing music) is treated as "no speech"


def merge_regions(regions: list[tuple[float, float]], pad: float, join_gap: float, duration: float) -> list[tuple[float, float]]:
    """Pad speech regions (so words at the edges aren't clipped) and join ones separated by short gaps."""
    out: list[list[float]] = []
    for s, e in sorted(regions):
        s, e = max(0.0, s - pad), min(duration, e + pad)
        if out and s - out[-1][1] <= join_gap:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(round(s, 2), round(e, 2)) for s, e in out]


def _norm(t: str) -> str:
    return re.sub(r"[^\w\s]", "", t.lower()).strip()


def _looks_like_loop(text: str) -> bool:
    toks = _norm(text).split()
    return len(toks) >= 8 and len(set(toks)) / len(toks) < 0.4


STOCK_PHRASES = {"thank you", "thanks for watching", "thank you for watching", "thank you so much", "subscribe",
                 "please subscribe", "you", "bye", "music", "okay", "oh", "hmm", "yeah", "la la la"}


def _only_stock_phrases(text: str) -> bool:
    parts = [p for p in re.split(r"[.!?,]+", _norm_keep(text)) if p.strip()]
    return bool(parts) and all(p.strip() in STOCK_PHRASES for p in parts)


def _norm_keep(t: str) -> str:
    return re.sub(r"[^\w\s.!?,]", "", t.lower())


def clean_segments(segments: list[dict]) -> list[dict]:
    """Drop Whisper's hallucination patterns: low-confidence/no-speech segments, repeated lines, looping text."""
    out: list[dict] = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        if seg.get("no_speech_prob", 0) > 0.6 and seg.get("avg_logprob", 0) < -1.0:
            continue
        if (seg.get("avg_logprob", 0) < -1.2 and seg.get("no_speech_prob", 0) > 0.3) or _looks_like_loop(text):
            continue
        if out and _norm(out[-1]["text"]) == _norm(text):
            continue  # consecutive repeat
        out.append({"start": round(float(seg.get("start", 0)), 2), "end": round(float(seg.get("end", 0)), 2), "text": text})
    return out


def separate_in_windows(stereo, sr: int, window_s: int, separate) -> "np.ndarray":
    """Run vocal separation window by window so memory stays bounded for hour-long videos.
    `separate` maps a (2, n) chunk to mono vocals (n,); results are joined on the CPU."""
    import numpy as np

    n, step = stereo.shape[1], window_s * sr
    parts = [separate(stereo[:, i:i + step]) for i in range(0, n, step)]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


class AudioCleaner:
    """Separates vocals from music (Demucs htdemucs) and finds speech regions (Silero VAD)."""

    def __init__(self):
        self._lock = Lock()
        self._sep = None
        self._vad = None

    def _load(self):
        if self._sep is None:
            import torch
            from demucs.pretrained import get_model
            from silero_vad import load_silero_vad

            self._dev = "mps" if torch.backends.mps.is_available() else "cpu"
            self._sep = get_model("htdemucs")
            self._sep.eval()
            self._vad = load_silero_vad()

    def speech(self, wav: Path):
        """Returns (vocals as 16 kHz mono float32, [(start_s, end_s), ...])."""
        import tempfile

        import numpy as np
        import torch
        from demucs.apply import apply_model
        from silero_vad import get_speech_timestamps

        with self._lock:
            self._load()
            with tempfile.TemporaryDirectory() as d:
                st = Path(d) / "st.wav"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "2", "-ar", "44100",
                                "-sample_fmt", "s16", str(st)], check=True)
                stereo = _read_pcm(st)
                vocal_idx = self._sep.sources.index("vocals")

                def separate(chunk):
                    with torch.no_grad():
                        src = apply_model(self._sep, torch.from_numpy(np.ascontiguousarray(chunk))[None].to(self._dev),
                                          device=self._dev, progress=False)[0]
                    out = src[vocal_idx].mean(0).cpu().numpy()
                    del src
                    if self._dev == "mps":
                        torch.mps.empty_cache()
                    return out
                vocals = separate_in_windows(stereo, 44100, 300, separate)
                del stereo
                v44 = Path(d) / "v44.wav"
                _write_pcm(v44, vocals, 44100)
                v16 = Path(d) / "v16.wav"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(v44), "-ac", "1", "-ar", "16000", str(v16)],
                               check=True)
                audio = _read_pcm(v16)[0]
            ts = get_speech_timestamps(torch.from_numpy(audio), self._vad, sampling_rate=16000, min_speech_duration_ms=300)
        return audio, [(x["start"] / 16000, x["end"] / 16000) for x in ts]


def _read_pcm(path: Path):
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return np.ascontiguousarray(a.reshape(-1, ch).T)


def _write_pcm(path: Path, mono, rate: int) -> None:
    import wave

    import numpy as np

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(mono, -1, 1) * 32767).astype(np.int16).tobytes())


class MlxWhisperTranscriber:
    """Vocals-only, speech-regions-only Whisper (large-v3-turbo on the Mac GPU), with hallucination filtering.

    English translation of non-English speech is left to Claude.
    """

    def __init__(self, model: str = "mlx-community/whisper-large-v3-turbo", cleaner=None, language: str | None = None):
        self.model = model
        self.language = language  # None = detect per item (pipeline.steps.transcribe.language)
        self.cleaner = cleaner
        self._lock = Lock()

    def transcribe(self, wav: Path) -> Transcript:
        import mlx_whisper

        cleaner = self.cleaner or AudioCleaner()
        self.cleaner = cleaner
        audio, regions = cleaner.speech(wav)
        speech_s = sum(e - s for s, e in regions)
        if speech_s < MIN_SPEECH_S:
            return Transcript(text="", language=None, text_en="", segments=[], speech_seconds=speech_s)
        clips = merge_regions(regions, pad=0.3, join_gap=0.8, duration=len(audio) / 16000)
        with self._lock:  # one GPU job at a time
            out = mlx_whisper.transcribe(
                audio, path_or_hf_repo=self.model, task="transcribe", verbose=None,
                condition_on_previous_text=False,
                clip_timestamps=",".join(f"{s:.2f},{e:.2f}" for s, e in clips),
                no_speech_threshold=0.6, compression_ratio_threshold=2.4, logprob_threshold=-1.0,
                **({"language": self.language} if self.language else {}))
        segments = clean_segments(out.get("segments") or [])
        text = " ".join(s["text"] for s in segments).strip()
        if _only_stock_phrases(text) and speech_s < 6:
            segments, text = [], ""  # Whisper's favourite hallucinations on short vocal-ish music
        lang = out.get("language") if text else None
        return Transcript(text=text, language=lang, text_en=text if lang == "en" else "", segments=segments,
                          speech_seconds=speech_s)


def transcribe_step(session: Session, reel: Reel, storage: Storage, transcriber: Transcriber) -> None:
    wav = storage.reel_dir(reel.id) / "audio.wav"
    if (reel.features or {}).get("captions") and reel.transcript_original:
        wav.unlink(missing_ok=True)  # creator's own subtitles are better than speech recognition
        return
    if wav.exists():
        t = transcriber.transcribe(wav)
    else:
        t = Transcript(text="", language=None, text_en="")
    reel.transcript_original, reel.transcript_lang, reel.transcript_en = t.text, t.language, t.text_en
    reel.transcript_segments = t.segments or None
    reel.features = {**(reel.features or {}), "speech_seconds": round(t.speech_seconds, 1)}
    session.flush()
    wav.unlink(missing_ok=True)  # only needed for transcription
