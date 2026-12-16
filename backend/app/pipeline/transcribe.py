import logging
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import Reel
from app.storage import Storage

log = logging.getLogger("reel.transcribe")


@dataclass
class Transcript:
    text: str
    language: str | None
    text_en: str
    segments: list = field(default_factory=list)  # [{start, end, text}] in seconds
    speech_seconds: float = 0.0


class Transcriber(Protocol):
    def transcribe(self, wav: Path) -> Transcript: ...


MIN_SPEECH_S = 1.5  # less speech than this (found in the original mix) is treated as "no speech"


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


def whisper_temperatures(fallbacks: int) -> tuple[float, ...]:
    """Whisper's decoding temperatures: 0, then up to `fallbacks` retries at +0.2 each (Whisper's own default is five
    retries up to 1.0, which on hard audio mostly re-decodes the same stretch and adds made-up text)."""
    return tuple(round(0.2 * k, 1) for k in range(max(0, fallbacks) + 1))


class AudioCleaner:
    """Finds speech regions (Silero VAD) and, when asked, separates vocals from music (Demucs htdemucs).

    Speech is first looked for in the original mix: no speech there (music, ambience) = nothing to transcribe, and
    Demucs never runs. (Separating first made Whisper hear "vocals" in instrumentals and invent lyrics.) With
    speech found and separation on, Demucs runs and the regions are re-found on the vocals.

    `separate`: "on" | "off" | "auto" (or True / False). auto = only when Demucs would run on an NVIDIA GPU: on a CPU
    or Apple GPU it made Whisper ~3x slower and less accurate on real saves (its artefacts triggered Whisper's
    temperature retries). `device` (None / "auto" = best available, or cpu / cuda / mps) runs Demucs."""

    def __init__(self, device: str | None = None, separate: bool | str = "auto"):
        self._lock = Lock()
        self._sep = None
        self._vad = None
        self.device = device
        self.separate = separate

    def separating(self) -> bool:
        if self.separate == "auto":
            from app.pipeline.devices import torch_device

            return torch_device(self.device) == "cuda"
        if isinstance(self.separate, str):
            return self.separate == "on"
        return bool(self.separate)

    def _load_vad(self):
        if self._vad is None:
            from silero_vad import load_silero_vad

            self._vad = load_silero_vad()

    def _load(self):
        if self._sep is None:
            from demucs.pretrained import get_model

            self._sep = get_model("htdemucs")
            self._sep.eval()

    def _vocals(self, wav: Path, d: Path):
        import numpy as np
        import torch
        from demucs.apply import apply_model

        from app.pipeline.devices import empty_cache, gpu_section, torch_device

        self._load()
        dev = torch_device(self.device)
        st = d / "st.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "2", "-ar", "44100",
                        "-sample_fmt", "s16", str(st)], check=True)
        stereo = _read_pcm(st)
        vocal_idx = self._sep.sources.index("vocals")

        def separate(chunk):
            with torch.no_grad():
                src = apply_model(self._sep, torch.from_numpy(np.ascontiguousarray(chunk))[None].to(dev),
                                  device=dev, progress=False)[0]
            out = src[vocal_idx].mean(0).cpu().numpy()
            del src
            empty_cache(dev)
            return out
        with gpu_section(dev):  # the visual step may be using the same torch GPU on the side lane
            vocals = separate_in_windows(stereo, 44100, 300, separate)
        del stereo
        v44 = d / "v44.wav"
        _write_pcm(v44, vocals, 44100)
        return v44

    @staticmethod
    def _mono16(src: Path, d: Path, name: str):
        out = Path(d) / name
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000", str(out)],
                       check=True)
        return _read_pcm(out)[0]

    def _regions(self, audio) -> list[tuple[float, float]]:
        import torch
        from silero_vad import get_speech_timestamps

        ts = get_speech_timestamps(torch.from_numpy(audio), self._vad, sampling_rate=16000, min_speech_duration_ms=300)
        return [(x["start"] / 16000, x["end"] / 16000) for x in ts]

    def speech(self, wav: Path):
        """Returns (16 kHz mono float32 audio — the vocals when separated, else the mix — and [(start_s, end_s), ...])."""
        import tempfile

        with self._lock:
            self._load_vad()
            with tempfile.TemporaryDirectory() as d:
                audio = self._mono16(wav, Path(d), "mix16.wav")
                regions = self._regions(audio)
                if sum(e - s for s, e in regions) < MIN_SPEECH_S or not self.separating():
                    return audio, regions  # no speech in the mix: skip Demucs (and, upstream, Whisper)
                audio = self._mono16(self._vocals(wav, Path(d)), Path(d), "v16.wav")
            return audio, self._regions(audio)


def _read_pcm(path: Path):
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return np.ascontiguousarray(a.reshape(-1, ch).T)


def _write_pcm(path, mono, rate: int) -> None:
    """16-bit mono WAV to a path or a binary file object."""
    import wave

    import numpy as np

    with wave.open(str(path) if isinstance(path, (str, Path)) else path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(mono, -1, 1) * 32767).astype(np.int16).tobytes())


def finish_transcript(segments: list[dict], language: str | None, speech_s: float) -> Transcript:
    """The engine-independent end of transcription: drop hallucinations, join the text, and keep English as is
    (English translation of non-English speech is left to the AI in the understand step)."""
    segments = clean_segments(segments)
    text = " ".join(s["text"] for s in segments).strip()
    if _only_stock_phrases(text) and speech_s < 6:
        segments, text = [], ""  # Whisper's favourite hallucinations on short vocal-ish music
    lang = (language or None) if text else None
    return Transcript(text=text, language=lang, text_en=text if lang == "en" else "", segments=segments,
                      speech_seconds=speech_s)


class SpeechRegionTranscriber:
    """Base for engines: speech regions only (Silero VAD; nothing is decoded when the mix has no speech), optionally
    vocals only (Demucs), then `_recognise` on those regions, then hallucination filtering. Subclasses implement `_recognise(audio, clips) -> (segments, language)` where
    `audio` is 16 kHz mono float32, `clips` [(start_s, end_s)], and each segment a dict with start, end, text and,
    when the engine has them, avg_logprob / no_speech_prob (used to drop low-confidence segments)."""

    language: str | None = None
    temperatures: tuple[float, ...] = whisper_temperatures(1)  # pipeline.steps.transcribe.temperature_fallback

    def __init__(self, cleaner=None, language: str | None = None):
        self.cleaner = cleaner
        self.language = language  # None = detect per item (pipeline.steps.transcribe.language)
        self._lock = Lock()

    def _recognise(self, audio, clips: list[tuple[float, float]]) -> tuple[list[dict], str | None]:
        raise NotImplementedError

    def transcribe(self, wav: Path) -> Transcript:
        cleaner = self.cleaner or AudioCleaner()
        self.cleaner = cleaner
        audio, regions = cleaner.speech(wav)
        speech_s = sum(e - s for s, e in regions)
        if speech_s < MIN_SPEECH_S:
            return Transcript(text="", language=None, text_en="", segments=[], speech_seconds=speech_s)
        clips = merge_regions(regions, pad=0.3, join_gap=0.8, duration=len(audio) / 16000)
        with self._lock:  # one model job at a time
            segments, lang = self._recognise(audio, clips)
        return finish_transcript(segments, lang, speech_s)


# Short, engine-neutral Whisper model names (pipeline.steps.transcribe.model) and their MLX repos.
_MLX_REPOS = {"tiny": "whisper-tiny", "turbo": "whisper-large-v3-turbo", "large-v3-turbo": "whisper-large-v3-turbo",
              "large": "whisper-large-v3-mlx", "distil-large-v3": "distil-whisper-large-v3",
              "distil-medium.en": "distil-whisper-medium.en"}
_MLX_SUFFIXED = {"tiny.en", "base", "base.en", "small", "small.en", "medium", "medium.en", "large-v1", "large-v2",
                 "large-v3"}


def mlx_repo(model: str) -> str:
    """"large-v3-turbo" -> "mlx-community/whisper-large-v3-turbo"; a repo id (or unknown name) is used as is."""
    if model in _MLX_REPOS:
        return f"mlx-community/{_MLX_REPOS[model]}"
    if model in _MLX_SUFFIXED:
        return f"mlx-community/whisper-{model}-mlx"
    return model


def faster_whisper_model(model: str) -> str:
    """"mlx-community/whisper-large-v3-turbo" -> "large-v3-turbo" (a config written for MLX keeps working on Linux);
    faster-whisper's own names, CTranslate2 repo ids and local paths are used as is."""
    m = re.fullmatch(r"mlx-community/(distil-)?whisper-([\w.-]+?)(-mlx)?(-(?:\d+bit|fp16|fp32|f16|q4))?", model)
    if not m:
        return model
    name = ("distil-" if m.group(1) else "") + m.group(2)
    return name


class MlxWhisperTranscriber(SpeechRegionTranscriber):
    """Whisper on the Mac GPU with MLX (Apple Silicon only): large-v3-turbo by default."""

    def __init__(self, model: str = "large-v3-turbo", cleaner=None, language: str | None = None):
        super().__init__(cleaner, language)
        self.model = model

    def _recognise(self, audio, clips):
        import mlx_whisper

        out = mlx_whisper.transcribe(
            audio, path_or_hf_repo=mlx_repo(self.model), task="transcribe", verbose=None,
            condition_on_previous_text=False, temperature=tuple(self.temperatures),
            clip_timestamps=",".join(f"{s:.2f},{e:.2f}" for s, e in clips),
            no_speech_threshold=0.6, compression_ratio_threshold=2.4, logprob_threshold=-1.0,
            **({"language": self.language} if self.language else {}))
        return out.get("segments") or [], out.get("language")


class FasterWhisperTranscriber(SpeechRegionTranscriber):
    """Whisper with CTranslate2 (faster-whisper): Linux, Windows and Intel/Apple CPUs, and NVIDIA GPUs.

    `device`: auto (CUDA if CTranslate2 sees a GPU, else CPU) | cpu | cuda (mps means cpu: CTranslate2 has no Apple
    GPU backend). `compute_type`: auto (float16 on CUDA, int8 on the CPU) or any CTranslate2 type (int8_float16,
    float32, …). Models download from Hugging Face on first use (HF_HOME)."""

    _models: dict = {}
    _load_lock = Lock()

    def __init__(self, model: str = "large-v3-turbo", cleaner=None, language: str | None = None,
                 device: str | None = "auto", compute_type: str = "auto", beam_size: int = 5, cpu_threads: int = 0):
        super().__init__(cleaner, language)
        self.model, self.device, self.compute_type = model, device, compute_type
        self.beam_size, self.cpu_threads = beam_size, cpu_threads

    @staticmethod
    def resolve_device(device: str | None) -> str:
        if device in ("cpu", "mps"):
            return "cpu"
        try:
            import ctranslate2

            gpus = ctranslate2.get_cuda_device_count()
        except Exception:  # noqa: BLE001
            gpus = 0
        if device == "cuda" and not gpus:
            log.warning("faster-whisper: device cuda was asked for but CTranslate2 sees no GPU; using the CPU")
        return "cuda" if gpus else "cpu"

    def _whisper(self):
        device = self.resolve_device(self.device)
        compute = self.compute_type if self.compute_type not in (None, "", "auto") else (
            "float16" if device == "cuda" else "int8")
        key = (faster_whisper_model(self.model), device, compute, self.cpu_threads)
        with self._load_lock:
            if key not in self._models:
                from faster_whisper import WhisperModel

                self._models.clear()  # one model per process: a config change frees the previous one
                log.info("loading faster-whisper %s on %s (%s)", key[0], device, compute)
                self._models[key] = WhisperModel(key[0], device=device, compute_type=compute,
                                                 cpu_threads=self.cpu_threads)
            return self._models[key]

    def _recognise(self, audio, clips):
        model = self._whisper()
        segs, info = model.transcribe(
            audio, task="transcribe", language=self.language or None, beam_size=self.beam_size,
            condition_on_previous_text=False, clip_timestamps=[t for c in clips for t in c],
            temperature=list(self.temperatures),
            no_speech_threshold=0.6, compression_ratio_threshold=2.4, log_prob_threshold=-1.0)
        out = [{"start": s.start, "end": s.end, "text": s.text, "avg_logprob": s.avg_logprob,
                "no_speech_prob": s.no_speech_prob} for s in segs]  # a generator: decoding happens here
        return out, getattr(info, "language", None)


# ISO 639-1 codes for the language names OpenAI-style verbose_json returns ("english", "hindi", …)
_LANGUAGE_CODES = {
    "english": "en", "hindi": "hi", "urdu": "ur", "bengali": "bn", "punjabi": "pa", "marathi": "mr", "gujarati": "gu",
    "tamil": "ta", "telugu": "te", "kannada": "kn", "malayalam": "ml", "nepali": "ne", "spanish": "es",
    "french": "fr", "german": "de", "italian": "it", "portuguese": "pt", "dutch": "nl", "russian": "ru",
    "ukrainian": "uk", "polish": "pl", "turkish": "tr", "arabic": "ar", "persian": "fa", "hebrew": "he",
    "chinese": "zh", "japanese": "ja", "korean": "ko", "vietnamese": "vi", "thai": "th", "indonesian": "id",
    "malay": "ms", "tagalog": "tl", "swedish": "sv", "norwegian": "no", "danish": "da", "finnish": "fi",
    "greek": "el", "czech": "cs", "romanian": "ro", "hungarian": "hu",
}


def language_code(lang: str | None) -> str | None:
    if not lang:
        return None
    lang = lang.strip().lower()
    if len(lang) <= 3:
        return lang
    return _LANGUAGE_CODES.get(lang)


class ApiTranscriber(SpeechRegionTranscriber):
    """Whisper as a service through LiteLLM's `transcription` (OpenAI-compatible /audio/transcriptions): OpenAI
    (`openai/whisper-1`), Groq (`groq/whisper-large-v3-turbo`), Azure, Deepgram, or any OpenAI-compatible server with
    `api_base` (e.g. a local faster-whisper-server / Speaches). Keys come from the environment (OPENAI_API_KEY,
    GROQ_API_KEY, …). Only speech regions are sent (everything else is silenced; music too when separate_vocals is on), and long
    audio goes in windows of `WINDOW_S` (the services cap uploads at ~25 MB)."""

    WINDOW_S = 600

    def __init__(self, model: str = "openai/whisper-1", cleaner=None, language: str | None = None,
                 api_base: str | None = None, timeout_s: float = 300):
        super().__init__(cleaner, language)
        self.model, self.api_base, self.timeout_s = model, api_base, timeout_s

    def _call(self, wav_bytes: bytes):
        import litellm

        kwargs = {"model": self.model, "file": ("speech.wav", wav_bytes), "response_format": "verbose_json",
                  "timeout": self.timeout_s}
        if self.language:
            kwargs["language"] = self.language
        if self.api_base:
            kwargs["api_base"] = self.api_base
        return litellm.transcription(**kwargs)

    @staticmethod
    def _field(obj, name, default=None):
        if isinstance(obj, dict):
            return obj.get(name, default)
        return getattr(obj, name, default)

    def _recognise(self, audio, clips):
        import io

        import numpy as np

        masked = np.zeros_like(audio)
        for s, e in clips:
            masked[int(s * 16000):int(e * 16000)] = audio[int(s * 16000):int(e * 16000)]
        out: list[dict] = []
        langs: list[str] = []
        total = len(audio) / 16000
        start = 0.0
        while start < total:
            end = min(total, start + self.WINDOW_S)
            inside = [(max(s, start), min(e, end)) for s, e in clips if e > start and s < end]
            if inside:
                buf = io.BytesIO()
                _write_pcm(buf, masked[int(start * 16000):int(end * 16000)], 16000)
                r = self._call(buf.getvalue())
                if lang := language_code(self._field(r, "language")):
                    langs.append(lang)
                segs = self._field(r, "segments") or []
                if segs:
                    for seg in segs:
                        d = {k: self._field(seg, k) for k in ("start", "end", "text", "avg_logprob", "no_speech_prob")}
                        d["start"], d["end"] = float(d["start"] or 0) + start, float(d["end"] or 0) + start
                        out.append({k: v for k, v in d.items() if v is not None})
                elif (text := (self._field(r, "text") or "").strip()):  # a service without segments: one per window
                    out.append({"start": inside[0][0], "end": inside[-1][1], "text": text})
            start = end
        return out, (max(set(langs), key=langs.count) if langs else None)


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
