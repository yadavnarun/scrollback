"""Transcription engines (auto / mlx-whisper / faster-whisper / api / plugins), torch devices, and their config."""
import io
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from app.config import ConfigError, get_settings
from app.pipeline import transcribers
from app.pipeline.registry import TranscribeOptions
from app.pipeline.transcribe import (ApiTranscriber, FasterWhisperTranscriber, Transcript, faster_whisper_model,
                                     language_code, mlx_repo)
from app.pipeline.transcribers import ConfiguredTranscriber, get_engine


class FakeCleaner:
    def __init__(self, regions, seconds=10):
        self.regions, self.seconds = regions, seconds
        self.device = self.separate = None

    def speech(self, wav):
        return np.full(16000 * self.seconds, 0.1, dtype=np.float32), self.regions


class FakeWhisperModel:
    def __init__(self, segments, language="en"):
        self.segments, self.language, self.kwargs = segments, language, None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        segs = (SimpleNamespace(**{"avg_logprob": -0.2, "no_speech_prob": 0.01, **s}) for s in self.segments)
        return segs, SimpleNamespace(language=self.language)


def _fw(monkeypatch, segments, language="en", regions=((1.0, 4.0),), **kw):
    model = FakeWhisperModel(segments, language)
    t = FasterWhisperTranscriber("large-v3-turbo", cleaner=FakeCleaner(list(regions)), **kw)
    monkeypatch.setattr(t, "_whisper", lambda: model)
    return t, model


def test_faster_whisper_english_copies_text_and_uses_regions(monkeypatch, tmp_path):
    t, model = _fw(monkeypatch, [{"start": 1.0, "end": 2.5, "text": " Open with the payoff."}])
    out = t.transcribe(tmp_path / "a.wav")
    assert (out.text, out.language, out.text_en) == ("Open with the payoff.", "en", "Open with the payoff.")
    assert out.segments == [{"start": 1.0, "end": 2.5, "text": "Open with the payoff."}]
    k = model.kwargs
    assert k["clip_timestamps"] == [0.7, 4.3] and k["task"] == "transcribe" and k["language"] is None
    assert k["condition_on_previous_text"] is False and k["log_prob_threshold"] == -1.0


def test_faster_whisper_hindi_leaves_english_for_the_ai(monkeypatch, tmp_path):
    t, model = _fw(monkeypatch, [{"start": 1.0, "end": 3.0, "text": "नमस्ते दोस्तों"}], language="hi")
    t.language = "hi"  # pipeline.steps.transcribe.language
    out = t.transcribe(tmp_path / "a.wav")
    assert (out.text, out.language, out.text_en) == ("नमस्ते दोस्तों", "hi", "")
    assert model.kwargs["language"] == "hi"


def test_faster_whisper_drops_low_confidence_segments(monkeypatch, tmp_path):
    t, _ = _fw(monkeypatch, [{"start": 1.0, "end": 2.0, "text": " real words here", "avg_logprob": -0.3},
                             {"start": 2.0, "end": 3.0, "text": " mumble", "avg_logprob": -1.5, "no_speech_prob": 0.7}])
    assert t.transcribe(tmp_path / "a.wav").text == "real words here"


def test_faster_whisper_device_and_precision(monkeypatch):
    import ctranslate2

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 0)
    assert FasterWhisperTranscriber.resolve_device("auto") == "cpu"
    assert FasterWhisperTranscriber.resolve_device("cuda") == "cpu"  # asked for a GPU that isn't there
    assert FasterWhisperTranscriber.resolve_device("mps") == "cpu"   # CTranslate2 has no Apple GPU backend
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    assert FasterWhisperTranscriber.resolve_device("auto") == "cuda"
    assert FasterWhisperTranscriber.resolve_device("cpu") == "cpu"

    built = []

    class WM:
        def __init__(self, name, device, compute_type, cpu_threads):
            built.append((name, device, compute_type))

    import faster_whisper

    monkeypatch.setattr(faster_whisper, "WhisperModel", WM)
    FasterWhisperTranscriber._models.clear()
    FasterWhisperTranscriber("mlx-community/whisper-small-mlx", device="auto")._whisper()
    FasterWhisperTranscriber("tiny", device="cpu")._whisper()
    FasterWhisperTranscriber("tiny", device="cpu")._whisper()  # cached
    FasterWhisperTranscriber._models.clear()
    assert built == [("small", "cuda", "float16"), ("tiny", "cpu", "int8")]


def test_model_names_translate_between_engines():
    assert mlx_repo("large-v3-turbo") == "mlx-community/whisper-large-v3-turbo"
    assert mlx_repo("small") == "mlx-community/whisper-small-mlx"
    assert mlx_repo("mlx-community/whisper-tiny") == "mlx-community/whisper-tiny"
    assert faster_whisper_model("mlx-community/whisper-large-v3-turbo") == "large-v3-turbo"
    assert faster_whisper_model("mlx-community/whisper-medium-mlx-8bit") == "medium"
    assert faster_whisper_model("Systran/faster-whisper-small") == "Systran/faster-whisper-small"


def test_auto_engine_is_mlx_on_apple_silicon_else_faster_whisper(monkeypatch):
    monkeypatch.setattr(transcribers, "is_apple_silicon", lambda: False)
    assert get_engine("auto").name == "faster-whisper"
    with pytest.raises(ValueError, match="Apple Silicon"):
        get_engine("mlx-whisper")
    monkeypatch.setattr(transcribers, "is_apple_silicon", lambda: True)
    monkeypatch.setattr(transcribers, "find_spec", lambda name: object())
    assert get_engine("auto").name == "mlx-whisper"
    with pytest.raises(ValueError, match="unknown transcription engine"):
        get_engine("whisper.cpp")


def test_configured_transcriber_follows_the_config(monkeypatch, tmp_path):
    built = []

    class Engine:
        name, description = "fake", ""

        def available(self):
            return None

        def create(self, options, cleaner):
            built.append((options.model, options.device))
            return SimpleNamespace(language=None, transcribe=lambda wav: Transcript("hi", "en", "hi"))

    monkeypatch.setattr(transcribers, "get_engine", lambda name: Engine())
    cleaner = FakeCleaner([])
    t = ConfiguredTranscriber(cleaner=cleaner)
    t.configure(TranscribeOptions(model="small", device="cpu", separate_vocals=False))
    t.transcribe(tmp_path / "a.wav")
    t.configure(TranscribeOptions(model="small", device="cpu", separate_vocals=False, language="hi"))
    t.transcribe(tmp_path / "a.wav")  # a language change needs no new model
    assert t._impl.language == "hi"
    t.configure(TranscribeOptions(model="medium", device="cpu"))
    t.transcribe(tmp_path / "a.wav")
    assert built == [("small", "cpu"), ("medium", "cpu")]
    assert (cleaner.device, cleaner.separate) == ("cpu", "auto")  # the default: separate only on an NVIDIA GPU
    assert TranscribeOptions(separate_vocals=False).separate_vocals == "off"  # older configs' booleans still work
    assert TranscribeOptions(separate_vocals=True).separate_vocals == "on"


def test_engine_plugins_are_registered(monkeypatch):
    class WhisperCpp:
        name, description = "whisper-cpp", "whisper.cpp server"

        def create(self, options, cleaner):
            return None

    class Bad:
        name = "auto"  # built-in name

        def create(self, options, cleaner):
            return None

    eps = [SimpleNamespace(name="wc", value="x:WhisperCpp", load=lambda: WhisperCpp),
           SimpleNamespace(name="bad", value="x:Bad", load=lambda: Bad)]
    monkeypatch.setattr(transcribers, "entry_points", lambda group: eps if group == transcribers.ENTRY_POINT_GROUP else [])
    transcribers.cache_clear()
    try:
        assert transcribers.engine_names() == ["auto", "mlx-whisper", "faster-whisper", "api", "whisper-cpp"]
        assert get_engine("whisper-cpp").name == "whisper-cpp"
        assert TranscribeOptions(engine="whisper-cpp").engine == "whisper-cpp"
    finally:
        transcribers.cache_clear()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    path = tmp_path / "scrollback.yaml"
    monkeypatch.setenv("SCROLLBACK_CONFIG", str(path))
    get_settings.cache_clear()

    def write(text):
        path.write_text(text)
        get_settings.cache_clear()
        return get_settings()
    yield write
    get_settings.cache_clear()


def test_engine_and_devices_in_the_yaml(cfg):
    s = cfg("pipeline:\n  steps:\n    transcribe: {engine: faster-whisper, device: cpu, compute_type: int8, beam_size: 1}\n"
            "    visual: {device: cuda}\n")
    t = s.pipeline.step("transcribe")
    assert (t.engine, t.device, t.compute_type, t.beam_size, t.model) == ("faster-whisper", "cpu", "int8", 1, "large-v3-turbo")
    assert s.pipeline.step("visual").device == "cuda"
    with pytest.raises(ConfigError, match="unknown engine 'whisper.cpp'"):
        cfg("pipeline:\n  steps:\n    transcribe: {engine: whisper.cpp}\n")
    with pytest.raises(ConfigError, match="visual.device"):
        cfg("pipeline:\n  steps:\n    visual: {device: tpu}\n")


def test_legacy_whisper_model_env_still_works(cfg, monkeypatch):
    monkeypatch.setenv("WHISPER_MODEL", "mlx-community/whisper-small")
    s = cfg("")
    assert s.pipeline.step("transcribe").model == "mlx-community/whisper-small"
    assert faster_whisper_model(s.whisper_model) == "small"


def test_visual_step_sets_the_torch_device(db_session, tmp_path, cfg):
    from app.models import Reel
    from app.pipeline.registry import StepContext, get_step
    from app.pipeline.visual import EasyOcrEngine, HybridOcr, TransNetShotDetector
    from app.storage import Storage

    s = cfg("pipeline:\n  steps:\n    visual: {device: cpu}\n")
    shots, easy = TransNetShotDetector(), EasyOcrEngine(["en"])
    deps = SimpleNamespace(shots=shots, ocr=HybridOcr(rapid=object(), easy=easy), max_keyframes=None, long_video_s=None)
    r = Reel(source_key="dev", url="u", kind="web")
    db_session.add(r)
    db_session.flush()
    ctx = StepContext(session=db_session, item=r, storage=Storage(tmp_path), deps=deps,
                      options=s.pipeline.step("visual"), settings=s)
    get_step("visual").run(ctx)  # a web page without images: nothing to look at, but the device is set
    assert shots.device == "cpu" and easy.device == "cpu"


def test_torch_device_falls_back_to_cpu(monkeypatch):
    from app.pipeline import devices

    monkeypatch.setattr(devices, "_available", lambda: (False, False))
    assert devices.torch_device("auto") == "cpu"
    assert devices.torch_device("cuda") == "cpu"
    assert devices.torch_device("mps") == "cpu"
    monkeypatch.setattr(devices, "_available", lambda: (True, True))
    assert devices.torch_device("auto") == "cuda"
    assert devices.torch_device("mps") == "mps"
    monkeypatch.setattr(devices, "_available", lambda: (False, True))
    assert devices.torch_device(None) == "mps"


def test_transnet_rewrites_conv3d_only_on_apple_hardware(monkeypatch):
    from app.pipeline import visual

    monkeypatch.setattr(visual.sys, "platform", "linux")
    assert visual._wants_conv2d("mps") and not visual._wants_conv2d("cpu") and not visual._wants_conv2d("cuda")
    monkeypatch.setattr(visual.sys, "platform", "darwin")
    assert visual._wants_conv2d("cpu")


def _wav_seconds(data: bytes) -> float:
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / w.getframerate()


def test_api_transcriber_sends_speech_windows_and_offsets_timestamps(monkeypatch, tmp_path):
    calls = []

    def fake_call(self, wav_bytes):
        calls.append(_wav_seconds(wav_bytes))
        n = len(calls)
        return {"language": "english", "text": f"part {n}",
                "segments": [{"start": 1.0, "end": 2.0, "text": f" window {n} words", "avg_logprob": -0.2,
                              "no_speech_prob": 0.01}]}

    monkeypatch.setattr(ApiTranscriber, "_call", fake_call)
    monkeypatch.setattr(ApiTranscriber, "WINDOW_S", 4)
    # 12 s of audio, speech in the first and last windows only: the silent middle window is never sent
    t = ApiTranscriber("groq/whisper-large-v3-turbo", cleaner=FakeCleaner([(1.0, 3.0), (9.0, 11.0)], seconds=12))
    out = t.transcribe(tmp_path / "a.wav")
    assert calls == [4.0, 4.0]
    assert [s["start"] for s in out.segments] == [1.0, 9.0]
    assert out.language == "en" and out.text_en == out.text == "window 1 words window 2 words"


def test_api_transcriber_without_segments(monkeypatch, tmp_path):
    monkeypatch.setattr(ApiTranscriber, "_call", lambda self, b: SimpleNamespace(text="Ek baar suno", language="hi",
                                                                               segments=None))
    out = ApiTranscriber(cleaner=FakeCleaner([(2.0, 5.0)])).transcribe(tmp_path / "a.wav")
    assert out.segments == [{"start": 1.7, "end": 5.3, "text": "Ek baar suno"}]
    assert (out.language, out.text_en) == ("hi", "")


def test_api_transcriber_passes_options_to_litellm(monkeypatch):
    import litellm

    seen = {}
    monkeypatch.setattr(litellm, "transcription", lambda **k: seen.update(k) or {"text": ""})
    ApiTranscriber("openai/whisper-1", language="hi", api_base="http://whisper:8000/v1", timeout_s=42)._call(b"RIFF")
    assert seen["model"] == "openai/whisper-1" and seen["language"] == "hi" and seen["api_base"] == "http://whisper:8000/v1"
    assert seen["response_format"] == "verbose_json" and seen["timeout"] == 42 and seen["file"][1] == b"RIFF"


def test_language_codes():
    assert [language_code(x) for x in ("english", "Hindi", "en", None, "klingon")] == ["en", "hi", "en", None, None]


def test_audio_cleaner_without_vocal_separation_skips_demucs(tmp_path, monkeypatch):
    import subprocess

    from app.pipeline.transcribe import AudioCleaner

    wav = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-ac", "2", "-ar", "44100", str(wav)], check=True)
    c = AudioCleaner(separate=False)
    monkeypatch.setattr(c, "_load", lambda: pytest.fail("Demucs loaded although separate=False"))
    audio, regions = c.speech(wav)
    assert len(audio) == 32000 and regions == []


def test_reap_treats_our_pid_in_an_earlier_process_file_as_dead(tmp_path):
    import asyncio
    import json
    import os
    import socket

    from app import jobs

    d = tmp_path / "workers"
    d.mkdir()
    # written by an earlier process that had our pid (a container restarted in place)
    (d / "7.json").write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "process": "earlier"}))
    (d / "8.json").write_text(json.dumps({"pid": os.getppid(), "host": socket.gethostname()}))  # alive: kept
    ran = []

    class Conn:
        async def execute_query_async(self, q, **kw):
            ran.append(kw["id"])

    jobs.register_worker_process(9, tmp_path)  # this process: alive
    assert asyncio.run(jobs.reap_dead_workers(SimpleNamespace(connector=Conn()), tmp_path)) == [7]
    assert ran == [7] and (d / "8.json").exists() and (d / "9.json").exists()


@pytest.mark.slow
def test_real_faster_whisper_tiny_runs(tmp_path):
    from app.pipeline import media
    from app.pipeline.transcribe import AudioCleaner
    from tests.fakes import make_video

    v = make_video(tmp_path / "v.mp4", seconds=3)
    wav = media.extract_audio(v, tmp_path / "a.wav")
    result = FasterWhisperTranscriber("tiny", cleaner=AudioCleaner(device="cpu"), device="cpu").transcribe(wav)
    assert isinstance(result, Transcript)


def _sine_wav(tmp_path):
    import subprocess

    wav = tmp_path / "music.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-ac", "2", "-ar", "44100", str(wav)], check=True)
    return wav


def test_no_speech_in_the_mix_means_no_vocal_separation(tmp_path, monkeypatch):
    """VAD runs on the original mix first: music alone never reaches Demucs (which made Whisper invent lyrics)."""
    from app.pipeline.transcribe import AudioCleaner

    c = AudioCleaner(separate="on")
    monkeypatch.setattr(c, "_vocals", lambda *a: pytest.fail("Demucs ran on audio with no speech"))
    audio, regions = c.speech(_sine_wav(tmp_path))  # real Silero VAD on a tone: no speech
    assert len(audio) == 32000 and regions == []


def test_vocal_separation_only_after_speech_and_only_where_it_pays(tmp_path, monkeypatch):
    from app.pipeline import devices
    from app.pipeline.transcribe import AudioCleaner

    wav = _sine_wav(tmp_path)
    seen = []

    def cleaner(separate, device):
        c = AudioCleaner(separate=separate)
        found = iter([[(0.2, 1.8)], [(0.5, 1.5)]])  # in the mix, then in the vocals
        monkeypatch.setattr(c, "_regions", lambda audio: next(found))
        monkeypatch.setattr(c, "_vocals", lambda w, d: seen.append(separate) or w)
        monkeypatch.setattr(devices, "torch_device", lambda pref=None: device)
        return c

    assert cleaner("auto", "mps").speech(wav)[1] == [(0.2, 1.8)] and seen == []   # Apple GPU: not worth it
    assert cleaner("auto", "cpu").speech(wav)[1] == [(0.2, 1.8)] and seen == []   # CPU: ~3x slower, worse
    assert cleaner("auto", "cuda").speech(wav)[1] == [(0.5, 1.5)] and seen == ["auto"]  # NVIDIA GPU: cheap
    assert cleaner("on", "cpu").speech(wav)[1] == [(0.5, 1.5)] and seen == ["auto", "on"]
    assert cleaner("off", "cuda").speech(wav)[1] == [(0.2, 1.8)] and seen == ["auto", "on"]


def test_whisper_temperature_fallback_is_capped(monkeypatch, tmp_path):
    from app.pipeline.transcribe import whisper_temperatures

    assert whisper_temperatures(0) == (0.0,) and whisper_temperatures(1) == (0.0, 0.2)
    assert whisper_temperatures(5) == (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)  # Whisper's own default
    t, model = _fw(monkeypatch, [{"start": 1.0, "end": 2.5, "text": " Hi."}])
    t.transcribe(tmp_path / "a.wav")
    assert model.kwargs["temperature"] == [0.0, 0.2]  # default: one retry, not five

    class Engine:
        name, description = "fake", ""

        def available(self):
            return None

        def create(self, options, cleaner):
            return SimpleNamespace(language=None, temperatures=None, transcribe=lambda wav: Transcript("", None, ""))
    monkeypatch.setattr(transcribers, "get_engine", lambda name: Engine())
    ct = ConfiguredTranscriber(cleaner=FakeCleaner([]))
    ct.configure(TranscribeOptions(temperature_fallback=0))
    ct.transcribe(tmp_path / "a.wav")
    assert ct._impl.temperatures == (0.0,)
